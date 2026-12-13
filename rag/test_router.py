"""Garbage router output must fall back to lore_search. No Ollama needed: parse_decision is pure."""
import pytest

from router import parse_decision

QUESTION = "Who is Thor?"

GARBAGE = [
    "not json",
    "",
    "[]",
    "null",
    '"lore_search"',
    '{"tool": "nuke", "args": {}}',
    '{"args": {"question": "x"}}',
    '{"tool": "timeline", "args": null}',
    '{"tool": "timeline", "args": "Endgame"}',
    '{"tool": "timeline", "args": {}}',
    '{"tool": "timeline", "args": {"from_title": "  ", "to_title": null}}',
    '{"tool": "character_lookup", "args": {"name": ""}}',
    '{"tool": "character_lookup", "args": {"name": 5}}',
    '{"tool": "character_lookup"}',
]


@pytest.mark.parametrize("raw", GARBAGE)
def test_garbage_falls_back_to_lore(raw):
    d = parse_decision(raw, QUESTION)
    assert d["tool"] == "lore_search"
    assert d["fallback"] is True
    assert d["args"] == {"question": QUESTION}
    assert d["reason"]


def test_lore_without_args_uses_original_question():
    d = parse_decision('{"tool": "lore_search"}', QUESTION)
    assert d == {"tool": "lore_search", "args": {"question": QUESTION}, "fallback": False, "reason": ""}


def test_lore_ignores_rewritten_question():
    d = parse_decision('{"tool": "lore_search", "args": {"question": "rewritten"}}', QUESTION)
    assert d["args"] == {"question": QUESTION}


def test_valid_timeline_keeps_args():
    raw = '{"tool": "timeline", "args": {"from_title": "Endgame", "to_title": "", "question": "What did Bucky do?", "name": ""}}'
    d = parse_decision(raw, QUESTION)
    assert d["tool"] == "timeline" and d["fallback"] is False
    assert d["args"] == {"from_title": "Endgame", "question": "What did Bucky do?"}


def test_valid_character_keeps_name():
    d = parse_decision('{"tool": "character_lookup", "args": {"name": " Thor "}}', QUESTION)
    assert d["args"] == {"name": "Thor"} and d["fallback"] is False


def test_out_of_scope_needs_no_args():
    import json as _json
    from router import parse_decision
    d = parse_decision(_json.dumps({"tool": "out_of_scope", "args": {"question": "", "from_title": "", "to_title": "", "name": ""}}), "What is the capital of France?")
    assert d == {"tool": "out_of_scope", "args": {}, "fallback": False, "reason": ""}


def test_out_of_scope_answers_without_a_model_call(monkeypatch):
    import pipeline
    monkeypatch.setattr(pipeline, "ask_llm", lambda *a: (_ for _ in ()).throw(AssertionError("no model call")))
    r = pipeline.write_answer("What is the capital of France?", [], out_of_scope=True)
    assert r["dont_know"] and "Marvel Cinematic Universe" in r["answer"]
