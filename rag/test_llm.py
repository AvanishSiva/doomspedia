
import sys
from pathlib import Path
import time

import anthropic
try:
    import httpx2 as httpx  # newer Anthropic SDKs are built on httpx2, and the fake server must match
except ImportError:
    import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm 

FAST_RETRY = {"retry-after": "0"} 


def message(text: str = "Thanos [1].", stop_reason: str = "end_turn") -> httpx.Response:
    content = [{"type": "text", "text": text}] if text else []
    return httpx.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 10,
                  "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
    })


def rate_limited() -> httpx.Response:
    return httpx.Response(429, headers=FAST_RETRY, json={
        "type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}})


class Script(list):
    calls: list


@pytest.fixture
def fake_anthropic(monkeypatch):
    """Point llm.chat() at a fake server. Returns `script`: append responses, they're served in order."""
    script, calls = Script(), []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return script.pop(0)

    client = anthropic.Anthropic(
        api_key="test-key",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(llm, "PROVIDER", "anthropic")
    monkeypatch.setattr(llm, "_client", lambda: client)
    llm.reset_usage()
    script.calls = calls
    return script


def test_429_then_success_returns_the_answer(fake_anthropic):
    fake_anthropic += [rate_limited(), message("Thanos [1].")]
    text, usage = llm.chat("system", [{"role": "user", "content": "q"}])
    assert text == "Thanos [1]."
    assert len(fake_anthropic.calls) == 2  # the SDK retried once by itself


def test_429_every_time_raises_llm_unavailable(fake_anthropic):
    fake_anthropic += [rate_limited(), rate_limited(), rate_limited()]
    with pytest.raises(llm.LLMUnavailable):
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert len(fake_anthropic.calls) == 3  # first try + 2 retries, then give up


def test_server_error_every_time_raises_llm_unavailable(fake_anthropic):
    error = httpx.Response(529, headers=FAST_RETRY,
                           json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}})
    fake_anthropic += [error, error, error]
    with pytest.raises(llm.LLMUnavailable):
        llm.chat("system", [{"role": "user", "content": "q"}])


def test_bad_request_is_not_retried_or_hidden(fake_anthropic):
    fake_anthropic += [httpx.Response(400, json={
        "type": "error", "error": {"type": "invalid_request_error", "message": "bad schema"}})]
    with pytest.raises(anthropic.BadRequestError):
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert len(fake_anthropic.calls) == 1


def test_refusal_raises_llm_refused_and_still_counts_tokens(fake_anthropic):
    fake_anthropic += [message("", stop_reason="refusal")]
    with pytest.raises(llm.LLMRefused):
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert llm.total_usage()["calls"] == 1


def test_refusal_becomes_i_dont_know_in_ask_llm(fake_anthropic):
    from answer import DONT_KNOW, ask_llm
    fake_anthropic += [message("", stop_reason="refusal")]
    assert ask_llm("What is Doom's weakness?", "[1] Doctor Doom\nsome text") == DONT_KNOW

def test_long_retry_after_gives_up_now_instead_of_waiting(fake_anthropic):
    slow = httpx.Response(429, headers={"retry-after": "30"}, json={
        "type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}})
    fake_anthropic += [slow]
    start = time.monotonic()
    with pytest.raises(llm.LLMUnavailable):
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert time.monotonic() - start < 1        # 30 s is past the deadline, so no waiting at all
    assert len(fake_anthropic.calls) == 1


def test_router_passes_outage_up_instead_of_falling_back(monkeypatch):
    import router

    def down(question):
        raise llm.LLMUnavailable("provider down")

    monkeypatch.setattr(router, "ask_router", down)
    with pytest.raises(llm.LLMUnavailable):
        router.route("Who is Shuri?")


# ---------- out of money: no retries, and the breaker ----------

def error_response(status: int, error_type: str, message: str, code: str | None = None) -> httpx.Response:
    error = {"type": error_type, "message": message}
    if code:
        error["details"] = {"error_code": code}
    return httpx.Response(status, json={"type": "error", "error": error})


@pytest.mark.parametrize("response", [
    error_response(429, "rate_limit_error", "You have reached your API usage limits: ...",
                   "enforced_spend_limit_reached"),   # the usage tier's monthly cap
    error_response(400, "invalid_request_error",
                   "You have reached your specified API usage limits. You will regain access on 2027-01-01."),
    error_response(400, "invalid_request_error",
                   "You have reached your specified workspace API usage limits. You will regain access soon."),
    error_response(402, "billing_error", "There is an issue with your billing."),
], ids=["tier-cap-429", "own-limit-400", "workspace-limit-400", "billing-402"])
def test_spend_limit_gives_up_at_once(fake_anthropic, response):
    fake_anthropic += [response]
    with pytest.raises(llm.LLMOutOfMoney):
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert len(fake_anthropic.calls) == 1  # no retries: they can't succeed


def test_breaker_skips_the_llm_after_a_failure(fake_anthropic):
    fake_anthropic += [rate_limited(), rate_limited(), rate_limited()]
    with pytest.raises(llm.LLMUnavailable):
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert llm.llm_down()

    with pytest.raises(llm.LLMUnavailable):  # fails at once: no request sent
        llm.chat("system", [{"role": "user", "content": "q"}])
    assert len(fake_anthropic.calls) == 3


def test_breaker_closes_after_the_cooldown(fake_anthropic, monkeypatch):
    fake_anthropic += [rate_limited(), rate_limited(), rate_limited(), message("Back [1].")]
    with pytest.raises(llm.LLMUnavailable):
        llm.chat("system", [{"role": "user", "content": "q"}])
    real_now = time.monotonic()
    monkeypatch.setattr(llm.time, "monotonic", lambda: real_now + llm.DOWN_COOLDOWN + 1)
    assert llm.chat("system", [{"role": "user", "content": "q"}])[0] == "Back [1]."
