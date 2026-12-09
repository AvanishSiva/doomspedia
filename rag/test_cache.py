"""The two-level answer cache, with no network: in-memory Qdrant, fake vectors, a stub LLM check."""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api  # noqa: E402
import cache  # noqa: E402
import limits  # noqa: E402
from llm import LLMUnavailable  # noqa: E402

PAIRS = Path(__file__).resolve().parent.parent / "data" / "cache_pairs.jsonl"

VECTORS = {
    "Who rules Latveria?":            [1.0, 0.0, 0.0],
    "Who is the ruler of Latveria?":  [0.95, 0.31, 0.0],  # cosine 0.95: paraphrase
    "Who rules Wakanda?":             [0.97, 0.24, 0.0],  # cosine 0.97: near-miss, different name
    "What is Wakanda?":               [0.0, 1.0, 0.0],
    "Kang after Quantumania?":        [0.0, 0.0, 1.0],
    "Kang before Quantumania?":       [0.0, 0.1, 0.99],   # cosine 0.99: near-miss, before vs after
}

# What the stub LLM check says "same" to: (cached question, asked question).
SAME = {("Who rules Latveria?", "Who is the ruler of Latveria?")}


# ---------- the exact level ----------

def test_normalise_ignores_case_punctuation_and_filler():
    assert cache.normalise("Who is Shuri?") == cache.normalise("who is shuri") == "who shuri"
    assert cache.normalise("Tell me about Wakanda") == "wakanda"
    assert cache.normalise("Who is Peter Quill's father?") == "who peter quill father"
    assert cache.normalise("Cap’s shield") == "cap shield"


def test_normalise_keeps_question_words_numbers_and_word_order():
    assert cache.normalise("Why did Thanos want the stones?") != cache.normalise("How did Thanos want the stones?")
    assert cache.normalise("Who is the villain in Iron Man 2?") != cache.normalise("Who is the villain in Iron Man 3?")
    assert cache.normalise("Who killed Thanos?") != cache.normalise("Who did Thanos kill?")


def test_exact_level_merges_no_near_miss_pair():
    pairs = [json.loads(line) for line in PAIRS.open(encoding="utf-8") if line.strip()]
    leaked = [p["id"] for p in pairs if not p["should_hit"] and cache.normalise(p["a"]) == cache.normalise(p["b"])]
    assert leaked == []


# ---------- lookup, against an in-memory Qdrant ----------

@pytest.fixture
def mem_cache(monkeypatch):
    client = QdrantClient(":memory:")
    checks = []

    def stub_same_question(cached, asked):
        checks.append((cached, asked))
        return (cached, asked) in SAME

    monkeypatch.setattr(cache, "get_client", lambda: client)
    monkeypatch.setattr(cache, "embed_question_dense", lambda q: VECTORS[q])
    monkeypatch.setattr(cache, "threshold", lambda: 0.85)
    monkeypatch.setattr(cache, "VECTOR_SIZE", 3)
    monkeypatch.setattr(cache, "same_question", stub_same_question)
    cache.ensure_cache_collection()
    client.checks = checks
    return client


def remember(question, answer, after=None):
    cache.store(question, after, VECTORS[question], answer, [], "lore_search")


def test_exact_match_needs_no_llm_check(mem_cache):
    remember("Who rules Latveria?", "Doom.")
    hit, _ = cache.lookup("who rules latveria", None)
    assert hit["answer"] == "Doom." and hit["match"] == "exact"
    assert mem_cache.checks == []


def test_paraphrase_hits_when_the_llm_check_says_same(mem_cache):
    remember("Who rules Latveria?", "Doom.")
    hit, _ = cache.lookup("Who is the ruler of Latveria?", None)
    assert hit["answer"] == "Doom." and hit["match"] == "semantic"


def test_close_vector_misses_when_the_llm_check_says_different(mem_cache):
    remember("Kang after Quantumania?", "He was exiled.")
    hit, _ = cache.lookup("Kang before Quantumania?", None)  # cosine 0.99, but before != after
    assert hit is None
    assert mem_cache.checks == [("Kang after Quantumania?", "Kang before Quantumania?")]


def test_below_threshold_skips_the_llm_check(mem_cache):
    remember("Who rules Latveria?", "Doom.")
    hit, _ = cache.lookup("What is Wakanda?", None)  # cosine 0
    assert hit is None and mem_cache.checks == []


def test_cache_only_mode_serves_exact_matches_only(mem_cache):
    remember("Who rules Latveria?", "Doom.")
    assert cache.lookup("WHO RULES LATVERIA", None, verify=False)[0]["answer"] == "Doom."
    hit, vector = cache.lookup("Who is the ruler of Latveria?", None, verify=False)
    assert hit is None and vector is not None
    assert mem_cache.checks == []


def test_different_watch_point_misses(mem_cache):
    remember("Who rules Latveria?", "Doom.", after=None)
    assert cache.lookup("Who rules Latveria?", 5)[0] is None
    assert cache.lookup("Who is the ruler of Latveria?", 5)[0] is None


def test_second_candidate_used_when_closest_is_different(mem_cache):
    remember("Who rules Wakanda?", "Shuri.")     # closest to the question, but a different question
    remember("Who rules Latveria?", "Doom.")     # a little further, the same question
    hit, _ = cache.lookup("Who is the ruler of Latveria?", None)
    assert hit["answer"] == "Doom."
    assert len(mem_cache.checks) == 2


def test_llm_checks_are_capped(mem_cache, monkeypatch):
    monkeypatch.setattr(cache, "MAX_CHECKS", 1)
    remember("Who rules Wakanda?", "Shuri.")
    remember("Who rules Latveria?", "Doom.")
    hit, _ = cache.lookup("Who is the ruler of Latveria?", None)
    assert hit is None and len(mem_cache.checks) == 1


def test_same_question_twice_is_one_entry(mem_cache):
    remember("Who rules Latveria?", "Doom.")
    cache.store("who rules  latveria?", None, VECTORS["Who rules Latveria?"], "Doom again.", [], "lore_search")
    assert mem_cache.count(cache.CACHE_COLLECTION).count == 1


# ---------- the LLM check itself ----------

@pytest.mark.parametrize("reply", [
    LLMUnavailable("down"), '{"same": "yes"}', "not json", '{"other": true}', "null",
])
def test_llm_check_failure_means_different(monkeypatch, reply):
    def fake_chat(system, messages, schema=None):
        if isinstance(reply, Exception):
            raise reply
        return reply, {}

    monkeypatch.setattr(cache, "chat", fake_chat)
    assert cache.same_question("Who rules Latveria?", "Who is the ruler of Latveria?") is False


def test_llm_check_yes(monkeypatch):
    monkeypatch.setattr(cache, "chat", lambda system, messages, schema=None: ('{"same": true}', {}))
    assert cache.same_question("Who rules Latveria?", "Who is the ruler of Latveria?") is True


# ---------- through /ask ----------

class StubHit:
    payload = {"page_title": "Doctor Doom", "section_heading": "Intro", "text": "...", "source_url": "u"}
    score = 1.0


@pytest.fixture
def client(monkeypatch, mem_cache):
    calls = []

    def stub_graph_ask(question, after=None):
        calls.append(question)
        dont_know = question == "Who rules Wakanda?"
        return {"answer": "I don't know." if dont_know else "Doom rules Latveria [1].",
                "dont_know": dont_know, "tool": "lore_search",
                "citations": [] if dont_know else [{"n": 1, "page_title": "Doctor Doom", "source_url": "u"}],
                "hits": [StubHit()], "timings": {"route_ms": 1, "retrieve_ms": 1, "generate_ms": 1}}

    monkeypatch.setattr(api, "graph_ask", stub_graph_ask)
    monkeypatch.setattr(api, "store", limits.InMemoryStore())
    monkeypatch.setattr(limits, "DAILY_LIMIT", 10)
    tc = TestClient(api.app)
    tc.graph_calls = calls
    return tc


def ask(tc, question):
    return tc.post("/ask", json={"question": question}).json()


def test_second_ask_is_served_from_cache(client):
    first = ask(client, "Who rules Latveria?")
    second = ask(client, "Who is the ruler of Latveria?")
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["answer"] == first["answer"]
    assert second["citations"] == first["citations"]
    assert client.graph_calls == ["Who rules Latveria?"]  # the graph ran only once


def test_i_dont_know_is_not_cached(client):
    ask(client, "Who rules Wakanda?")
    again = ask(client, "Who rules Wakanda?")
    assert again["cached"] is False
    assert len(client.graph_calls) == 2


def test_broken_cache_still_answers(client, monkeypatch):
    def down(question, after):
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(cache, "lookup", down)
    r = client.post("/ask", json={"question": "Who rules Latveria?"})
    assert r.status_code == 200 and r.json()["cached"] is False


# ---------- cache-only mode: the LLM is down, out of money or rate-limited ----------

def graph_down(question, after=None):
    raise LLMUnavailable("Anthropic returned 529")


def test_llm_down_serves_an_exact_cached_answer(client, monkeypatch):
    ask(client, "Who rules Latveria?")                      # cached while the LLM worked
    monkeypatch.setattr(api, "graph_ask", graph_down)
    monkeypatch.setattr(api, "llm_down", lambda: "Anthropic returned 529")  # breaker open
    r = client.post("/ask", json={"question": "who rules latveria"})
    assert r.status_code == 200
    assert r.json()["degraded"] is True and r.json()["cached"] is True
    assert r.json()["answer"] == "Doom rules Latveria [1]."


def test_llm_down_and_nothing_cached_gives_the_friendly_message(client, monkeypatch):
    monkeypatch.setattr(api, "graph_ask", graph_down)
    r = client.post("/ask", json={"question": "Who rules Latveria?"})
    assert r.status_code == 200
    body = r.json()
    assert body["degraded"] is True and body["cached"] is False
    assert body["answer"] == api.RESTING_MESSAGE and body["citations"] == []


def test_llm_down_serves_no_paraphrase(client, monkeypatch, mem_cache):
    ask(client, "Who rules Latveria?")
    monkeypatch.setattr(api, "graph_ask", graph_down)
    monkeypatch.setattr(api, "llm_down", lambda: "Anthropic returned 529")  # breaker open
    body = ask(client, "Who is the ruler of Latveria?")
    assert body["degraded"] is True and body["answer"] == api.RESTING_MESSAGE
    assert mem_cache.checks == []   # no LLM check while it's down


def test_breaker_open_skips_the_graph(client, monkeypatch):
    monkeypatch.setattr(api, "llm_down", lambda: "spend limit")
    body = ask(client, "Who rules Latveria?")
    assert body["degraded"] is True
    assert client.graph_calls == []


def test_other_llm_errors_still_fail_loudly(client, monkeypatch):
    import httpx

    def bug(question, after=None):
        raise httpx.HTTPStatusError("400 bad request", request=httpx.Request("POST", "http://x"),
                                    response=httpx.Response(400))

    monkeypatch.setattr(api, "graph_ask", bug)
    assert client.post("/ask", json={"question": "Who rules Latveria?"}).status_code == 503
