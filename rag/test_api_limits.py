"""The daily limit through the real /ask endpoint. graph_ask is replaced by a stub: no LLM, no Qdrant."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api  # noqa: E402
import cache  # noqa: E402
import limits  # noqa: E402

TOKEN = "test-recruiter-token"


class StubHit:
    payload = {"page_title": "Shuri", "section_heading": "Intro", "text": "Shuri is...", "source_url": "u"}
    score = 1.0


def stub_graph_ask(question, after=None):
    return {"answer": "Shuri is Black Panther [1].", "tool": "character_lookup",
            "citations": [{"n": 1, "page_title": "Shuri", "source_url": "u"}], "hits": [StubHit()],
            "timings": {"route_ms": 1, "retrieve_ms": 1, "generate_ms": 1}}

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "graph_ask", stub_graph_ask)
    monkeypatch.setattr(api, "store", limits.InMemoryStore())  # fresh counters for every test
    monkeypatch.setattr(limits, "RECRUITER_TOKENS", [TOKEN])
    # Keep the real answer cache out of it: no Qdrant, no embeddings, nothing written.
    monkeypatch.setattr(cache, "lookup", lambda question, after, verify=True: (None, None))
    monkeypatch.setattr(cache, "store", lambda *args, **kwargs: None)
    return TestClient(api.app)

def ask(client, headers=None):
    return client.post("/ask", json={"question": "Who is Shuri?"}, headers=headers or {})


def test_eleventh_public_question_gets_the_friendly_limit(client):
    first_ten = [ask(client) for _ in range(10)]
    assert all(r.status_code == 200 for r in first_ten)

    r = ask(client)
    assert r.status_code == 429
    assert r.json()["limited"] is True
    assert r.json()["message"]
    assert r.json()["reset_at"]
    assert int(r.headers["Retry-After"]) > 0


def test_recruiter_token_is_never_limited(client):
    responses = [ask(client, headers={"X-Recruiter-Token": TOKEN}) for _ in range(11)]
    assert all(r.status_code == 200 for r in responses)
    assert not any(r.json().get("limited") for r in responses)

def test_client_ip_reads_lambda_context():
    from starlette.requests import Request

    def request(headers):
        return Request({"type": "http", "client": ("10.0.0.1", 1),
                        "headers": [(k.encode(), v.encode()) for k, v in headers.items()]})

    assert api.client_ip(request({})) == "10.0.0.1"
    ctx = json.dumps({"http": {"sourceIp": "1.2.3.4"}})
    assert api.client_ip(request({"x-amzn-request-context": ctx})) == "1.2.3.4"
    assert api.client_ip(request({"x-amzn-request-context": "junk"})) == "10.0.0.1"
    assert api.client_ip(request({"x-forwarded-for": "6.6.6.6"})) == "10.0.0.1"


@pytest.mark.skipif(not os.environ.get("DYNAMO_ENDPOINT"), reason="needs DynamoDB Local")
def test_dynamo_store_is_atomic():
    from limits import DynamoStore
    store = DynamoStore(os.environ.get("LIMITS_TABLE", "doomspedia-limits"), os.environ["DYNAMO_ENDPOINT"])
    key = f"test:{time.time()}"
    results = []
    threads = [threading.Thread(target=lambda: results.append(store.increment(key, 2_000_000_000)))
               for _ in range(20)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert sorted(results) == list(range(1, 21))


class BrokenStore:
    def increment(self, key, expires_at):
        raise RuntimeError("AccessDeniedException")


def test_broken_limit_store_fails_open(client, monkeypatch):
    monkeypatch.setattr(api, "store", BrokenStore())
    r = ask(client)
    assert r.status_code == 200 and not r.json().get("limited")


def test_counter_key_holds_no_raw_ip():
    store = limits.InMemoryStore()
    limits.check_limit(store, ip="203.0.113.7")
    [key] = store._counts
    assert "203.0.113.7" not in key and key.startswith("ip:")
    assert limits.ip_hash("203.0.113.7") == limits.ip_hash("203.0.113.7") != limits.ip_hash("203.0.113.8")
