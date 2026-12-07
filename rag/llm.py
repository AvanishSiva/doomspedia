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
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PROVIDER = os.environ.get("LLM_PROVIDER", "ollama")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
ANSWER_EFFORT = os.environ.get("ANSWER_EFFORT", "low")
MAX_TOKENS = 2048

MODEL = ANTHROPIC_MODEL if PROVIDER == "anthropic" else OLLAMA_MODEL

# Haiku 5.5, prompts up to 100k tokens (ours are ~2k). $ per million tokens, from the pricing page (7 Dec 2026).
HAIKU_PRICES = {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01}
PRICE_PER_MTOK = HAIKU_PRICES if PROVIDER == "anthropic" else dict.fromkeys(HAIKU_PRICES, 0.0)
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")

# Callers catch these to fall back (router) or return 503 (API), whichever provider is live.
LLM_ERRORS = (httpx.HTTPError, anthropic.APIError)

# Token counts from every chat() call since the last reset_usage(); used by the evals for $ per Ask.
_usage_log: list[dict] = []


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
    if PROVIDER == "anthropic":
        text, usage = _anthropic(system, messages, schema)
    elif PROVIDER == "ollama":
        text, usage = _ollama(system, messages, schema)
    else:
        raise ValueError(f"Unknown LLM_PROVIDER {PROVIDER!r}: use 'ollama' or 'anthropic'")
    _usage_log.append(usage)
    return text, usage


def _ollama(system: str, messages: list[dict], schema: dict | None) -> tuple[str, dict]:
    full = ([{"role": "system", "content": system}] if system else []) + messages
    body = {"model": OLLAMA_MODEL, "stream": False, "options": {"temperature": 0}, "messages": full}
    if schema:
        body["format"] = schema
    resp = httpx.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=300)
    resp.raise_for_status()
    data = resp.json()
    usage = {"input_tokens": data.get("prompt_eval_count", 0), "output_tokens": data.get("eval_count", 0)}
    return data["message"]["content"].strip(), usage


@lru_cache(maxsize=1)
def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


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

    resp = _client().messages.create(**kwargs)
    text = "".join(block.text for block in resp.content if block.type == "text")
    u = resp.usage
    usage = {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_write_tokens": u.cache_creation_input_tokens or 0,
        "cache_read_tokens": u.cache_read_input_tokens or 0,
    }
    return text.strip(), usage