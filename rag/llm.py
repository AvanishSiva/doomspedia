"""One chat function for every LLM call in rag/. Embeddings stay on Ollama (search.py, load.py).

    LLM_PROVIDER=ollama      dev   (OLLAMA_URL, OLLAMA_MODEL)
    LLM_PROVIDER=anthropic   live  (ANTHROPIC_API_KEY, ANTHROPIC_MODEL)

Settings come from the environment, or from .env in the repo root (git-ignored).
"""
import os
from functools import lru_cache
from pathlib import Path

import anthropic
import httpx
import time
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PROVIDER = os.environ.get("LLM_PROVIDER", "ollama")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
ANSWER_EFFORT = os.environ.get("ANSWER_EFFORT", "low")
MAX_TOKENS = 2048
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "10"))       
LLM_MAX_RETRIES = int(os.environ.get("LLM_MAX_RETRIES", "2"))  
LLM_DEADLINE = float(os.environ.get("LLM_DEADLINE", "15")) 

MODEL = ANTHROPIC_MODEL if PROVIDER == "anthropic" else OLLAMA_MODEL

# Haiku 5.5, prompts up to 100k tokens (ours are ~2k). $ per million tokens, from the pricing page (7 Dec 2026).
HAIKU_PRICES = {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01}
PRICE_PER_MTOK = HAIKU_PRICES if PROVIDER == "anthropic" else dict.fromkeys(HAIKU_PRICES, 0.0)
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")

_usage_log: list[dict] = []


class LLMUnavailable(Exception):
    """The provider is down, overloaded or rate-limiting us, and retries ran out. 8.5 serves cache-only."""

class LLMRefused(Exception):
    """The model declined to answer (stop_reason == "refusal"). Callers turn it into "I don't know"."""

    def __init__(self, usage: dict):
        super().__init__("model refused")
        self.usage = usage

LLM_ERRORS = (LLMUnavailable, httpx.HTTPError, anthropic.APIError)


def reset_usage() -> None:
    _usage_log.clear()


def total_usage() -> dict:
    totals = {k: sum(u.get(k, 0) for u in _usage_log) for k in USAGE_KEYS}
    return {**totals, "calls": len(_usage_log), "cost_usd": cost_usd(totals)}


def cost_usd(usage: dict) -> float:
    """input_tokens excludes cached tokens on Anthropic, so the four counts don't overlap."""
    return (usage.get("input_tokens", 0) * PRICE_PER_MTOK["input"]
            + usage.get("output_tokens", 0) * PRICE_PER_MTOK["output"]
            + usage.get("cache_write_tokens", 0) * PRICE_PER_MTOK["cache_write"]
            + usage.get("cache_read_tokens", 0) * PRICE_PER_MTOK["cache_read"]) / 1_000_000


def chat(system: str, messages: list[dict], schema: dict | None = None) -> tuple[str, dict]:
    """Send a system prompt plus messages; get back (text, usage).

    With a schema (the router): the reply is JSON matching it, and thinking is off.
    Without one (answers): plain text at ANSWER_EFFORT.
    """
    try:
        if PROVIDER == "anthropic":
            text, usage = _anthropic(system, messages, schema)
        elif PROVIDER == "ollama":
            text, usage = _ollama(system, messages, schema)
        else:
            raise ValueError(f"Unknown LLM_PROVIDER {PROVIDER!r}: use 'ollama' or 'anthropic'")
    except LLMRefused as e:
        _usage_log.append(e.usage)  
        raise
    _usage_log.append(usage)
    return text, usage


def _ollama(system: str, messages: list[dict], schema: dict | None) -> tuple[str, dict]:
    full = ([{"role": "system", "content": system}] if system else []) + messages
    body = {"model": OLLAMA_MODEL, "stream": False, "options": {"temperature": 0}, "messages": full}
    if schema:
        body["format"] = schema

    try:
        resp = httpx.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=300)
        resp.raise_for_status()
    except httpx.TransportError as e:  # not running, connection refused, timed out
        raise LLMUnavailable(f"Ollama unreachable: {e!r}") from e
    except httpx.HTTPStatusError as e:
        if e.response.status_code >= 500:
            raise LLMUnavailable(f"Ollama returned {e.response.status_code}") from e
        raise
    data = resp.json()
    usage = {"input_tokens": data.get("prompt_eval_count", 0), "output_tokens": data.get("eval_count", 0)}
    return data["message"]["content"].strip(), usage


@lru_cache(maxsize=1)
def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(timeout=LLM_TIMEOUT, max_retries=0)

def _retry_after(error: anthropic.APIStatusError) -> float | None:
    try:
        return float(error.response.headers.get("retry-after"))
    except (TypeError, ValueError):
        return None

def _create_with_deadline(kwargs: dict):
    deadline = time.monotonic() + LLM_DEADLINE
    for attempt in range(LLM_MAX_RETRIES + 1):
        remaining = deadline - time.monotonic()
        try:
            client = _client().with_options(timeout=min(LLM_TIMEOUT, remaining))
            return client.messages.create(**kwargs)
        except anthropic.APIConnectionError as e:  
            error, wait = e, 0.5 * 2 ** attempt
        except anthropic.APIStatusError as e:
            if e.status_code != 429 and e.status_code < 500:
                raise
            asked = _retry_after(e)
            error, wait = e, asked if asked is not None else 0.5 * 2 ** attempt

        remaining = deadline - time.monotonic()
        if attempt == LLM_MAX_RETRIES or wait >= remaining:
            raise LLMUnavailable(f"gave up after {attempt + 1} attempt(s): {error}") from error
        time.sleep(wait)


def _anthropic(system: str, messages: list[dict], schema: dict | None) -> tuple[str, dict]:
    kwargs = {"model": ANTHROPIC_MODEL, "max_tokens": MAX_TOKENS, "messages": messages}
    if system:
        # cache_control marks the system prompt for caching. The router's (~1.1k tokens) is
        # identical every call; prompts under 512 tokens (the answer system line) just don't cache.
        kwargs["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    if schema:
        kwargs["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
        kwargs["thinking"] = {"type": "disabled"}
    else:
        kwargs["output_config"] = {"effort": ANSWER_EFFORT}

    resp = _create_with_deadline(kwargs)

    text = "".join(block.text for block in resp.content if block.type == "text")
    u = resp.usage
    usage = {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_write_tokens": u.cache_creation_input_tokens or 0,
        "cache_read_tokens": u.cache_read_input_tokens or 0,
    }
    if resp.stop_reason == "refusal":
        raise LLMRefused(usage)
    return text.strip(), usage