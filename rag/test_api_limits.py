"""The daily limit through the real /ask endpoint. graph_ask is replaced by a stub: no LLM, no Qdrant."""
import sys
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