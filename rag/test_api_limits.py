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
import meta_capi  # noqa: E402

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


class CacheSpy:
    """A cache that always hits, and records whether /ask looked it up or wrote to it."""
    def __init__(self):
        self.lookups, self.stores = 0, 0

    def lookup(self, question, after, verify=True):
        self.lookups += 1
        return {"answer": "cached", "tool": "lore_search", "citations": []}, [0.0]

    def store(self, *args, **kwargs):
        self.stores += 1


@pytest.fixture
def spy(client, monkeypatch):
    spy = CacheSpy()
    monkeypatch.setattr(cache, "lookup", spy.lookup)
    monkeypatch.setattr(cache, "store", spy.store)
    return spy


def test_skip_cache_with_token_reaches_the_model(client, spy):
    r = ask(client, headers={"X-Recruiter-Token": TOKEN, "X-Skip-Cache": "1"})
    assert r.status_code == 200 and r.json()["cached"] is False
    assert spy.lookups == 0 and spy.stores == 0


@pytest.mark.parametrize("headers", [{"X-Skip-Cache": "1"},
                                     {"X-Skip-Cache": "1", "X-Recruiter-Token": "wrong"}])
def test_skip_cache_without_a_valid_token_changes_nothing(client, spy, headers):
    r = ask(client, headers=headers)
    assert r.status_code == 200 and r.json()["cached"] is True
    assert spy.lookups == 1


def test_limit_message_is_a_full_sentence(client):
    for _ in range(10):
        ask(client)
    assert ask(client).json()["message"].endswith(".")


def test_ask_logs_one_json_line_without_the_question(client):
    # Our own handler, not caplog: how caplog hooks into a non-propagating logger differs between
    # pytest versions (CI's newer one saw every line twice).
    import logging

    class Collect(logging.Handler):
        def __init__(self):
            super().__init__()
            self.lines = []

        def emit(self, record):
            self.lines.append(record.getMessage())

    handler = Collect()
    api.events.addHandler(handler)
    try:
        ask(client)
    finally:
        api.events.removeHandler(handler)
    [line] = [json.loads(m) for m in handler.lines]
    assert line["event"] == "ask" and line["cached"] == 0 and line["uncached_ms"] == line["total_ms"]
    assert "Shuri" not in json.dumps(line)


def test_oversized_body_is_rejected_before_the_limit_counts_it(client):
    r = client.post("/ask", content=json.dumps({"question": "Who is Shuri?", "pad": "a" * 20_000}),
                    headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert all(ask(client).status_code == 200 for _ in range(10))  # the big one didn't use a question


def test_chunked_oversized_body_is_rejected(client):
    def chunks():
        yield b'{"question": "Who is Shuri?", "pad": "'
        for _ in range(20):
            yield b"a" * 1000
        yield b'"}'
    r = client.post("/ask", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_health_shows_no_model_or_error_text(client, monkeypatch):
    monkeypatch.setattr(api, "get_client", lambda: (_ for _ in ()).throw(RuntimeError("https://secret-cluster.example")))
    body = client.get("/health").json()
    assert "secret-cluster" not in json.dumps(body)
    assert "model" not in json.dumps(body["checks"]["llm"])


# ---- 10.6: a limit per browser (X-Client-Id), with a shared ceiling per IP ----

import uuid  # noqa: E402


def device(n: int) -> dict:
    return {"X-Client-Id": str(uuid.UUID(int=n + 1))}


def test_two_browsers_on_one_network_get_ten_each(client):
    for d in (1, 2):
        assert all(ask(client, headers=device(d)).status_code == 200 for _ in range(10))
        r = ask(client, headers=device(d))
        assert r.status_code == 429 and r.json()["scope"] == "device"


def test_the_network_ceiling_stops_new_ids(client):
    for d in range(limits.IP_DAILY_LIMIT // limits.DAILY_LIMIT):  # 4 browsers x 10 = the whole ceiling
        for _ in range(limits.DAILY_LIMIT):
            assert ask(client, headers=device(d)).status_code == 200
    r = ask(client, headers=device(99))  # a brand-new ID (a private window) doesn't get round it
    assert r.status_code == 429 and r.json()["scope"] == "network"
    assert "network" in r.json()["message"]


def test_a_browser_over_its_limit_does_not_use_up_the_network(client):
    for _ in range(15):
        ask(client, headers=device(1))  # 10 allowed, 5 refused
    store = api.store
    [ip_key] = [k for k in store._counts if k.startswith("ip:")]
    assert store._counts[ip_key][0] == 10


@pytest.mark.parametrize("bad", ["", "not-a-uuid", "x" * 200, "' OR 1=1 --"])
def test_a_bad_client_id_falls_back_to_the_ip_limit(client, bad):
    assert all(ask(client, headers={"X-Client-Id": bad}).status_code == 200 for _ in range(10))
    r = ask(client, headers={"X-Client-Id": bad})
    assert r.status_code == 429 and r.json()["scope"] == "device"


def test_no_id_shares_the_counter_with_the_network(client):
    for _ in range(10):
        ask(client)  # an old copy of the site, or curl: the IP alone, limit 10
    assert ask(client).status_code == 429
    assert ask(client, headers=device(1)).status_code == 200  # a real browser still has room under 40


def test_client_id_is_normalised():
    assert limits.valid_client_id("3F2A1B4C-0000-4000-8000-000000000001") == "3f2a1b4c-0000-4000-8000-000000000001"
    assert limits.valid_client_id("nope") is None
    assert limits.valid_client_id(None) is None


def test_off_topic_answer_through_the_endpoint(client, monkeypatch):
    # The out_of_scope route skips the search, so the graph's state has no "hits" (this was a 500).
    def off_topic(question, after=None):
        return {"answer": "Doomspedia only covers the MCU.", "tool": "out_of_scope", "citations": [],
                "dont_know": True, "timings": {"route_ms": 1, "generate_ms": 0}}
    monkeypatch.setattr(api, "graph_ask", off_topic)
    r = ask(client)
    assert r.status_code == 200
    assert r.json()["chunks"] == [] and r.json()["tool"] == "out_of_scope"


def test_an_unexpected_error_is_a_clean_500_and_the_next_request_works(client, monkeypatch):
    def boom(question, after=None):
        raise RuntimeError("a bug")
    monkeypatch.setattr(api, "graph_ask", boom)
    r = ask(client)
    assert r.status_code == 500 and r.json() == {"detail": "Internal error"}
    monkeypatch.setattr(api, "graph_ask", stub_graph_ask)
    assert ask(client).status_code == 200


# Meta CAPI: a consented ask (body has `meta`) sends one Search event; no `meta` sends nothing.
EVENT_ID = "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c"


def test_consented_ask_sends_one_search_event(client, monkeypatch):
    monkeypatch.setenv("META_PIXEL_ID", "123")
    monkeypatch.setenv("META_CAPI_TOKEN", "t")
    sent = []
    monkeypatch.setattr(meta_capi, "_send", sent.append)
    r = client.post("/ask", json={"question": "Who is Shuri?", "meta": {"event_id": EVENT_ID}},
                    headers={"X-Client-Id": "6F1C2D3E-4A5B-4C6D-8E7F-901234567890"})
    assert r.status_code == 200
    assert [e["event_id"] for e in sent] == [EVENT_ID]
    assert "Shuri" not in str(sent)  # the question never goes to Meta


def test_ask_without_meta_sends_nothing(client, monkeypatch):
    monkeypatch.setenv("META_PIXEL_ID", "123")
    monkeypatch.setenv("META_CAPI_TOKEN", "t")
    sent = []
    monkeypatch.setattr(meta_capi, "_send", sent.append)
    assert client.post("/ask", json={"question": "Who is Shuri?"}).status_code == 200
    assert sent == []
