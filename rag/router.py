
from functools import lru_cache
import json, os
from pathlib import Path
import httpx
import logging

from tools import character_lookup, lore_search, timeline


#Constants
log = logging.getLogger("router")
ROUTER_PROMPT = os.environ.get("ROUTER_PROMPT", "router_v1")
ROUTER_MODEL = os.environ.get("ROUTER_MODEL", "qwen2.5:7b")
TOOLS = {"lore_search": lore_search, "timeline": timeline, "character_lookup": character_lookup}
TOOLS_ARGS = {
    "lore_search": ["question"],
    "timeline": ["from_title", "to_title", "question"],
    "character_lookup": ["name"],
}
TOOL_TO_ROUTE = {"lore_search": "lore", "timeline": "timeline", "character_lookup": "character"}
FALLBACK_TOOL = "lore_search"
SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {
            "type": "string",
            "enum": list(TOOLS)
        },
        "args":{
            "type": "object",
            "properties":{
                "question": {"type": "string"},
                "from_title": {"type": ["string", "null"]},
                "to_title": {"type": ["string", "null"]},
                "name": {"type": ["string", "null"]}
            },
            "required": ["question", "from_title", "to_title", "name"]
        }
    },
    "required": ["tool", "args"]
}


@lru_cache(maxsize=1)
def load_prompt(version: str) -> str:
    return (Path(__file__).resolve().parent / "prompts" / f"{version}.txt").read_text(encoding="utf-8")

def ask_router(question: str) -> dict:
    prompt = load_prompt(ROUTER_PROMPT).replace("{question}", question)
    ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434")

    response = httpx.post(
        f"{ollama_url}/api/chat",
        json = {
            "model" : ROUTER_MODEL,
            "stream": False,
            "format": SCHEMA,
            "options": {
                "temperature": 0.0,
            },
            "messages": [
                {"role": "user", "content": prompt}
            ]
        },
        timeout=120
    )
    response.raise_for_status()
    return response.json()["message"]["content"]

def fallback(question: str, reason: str) -> dict:
    return {"tool": FALLBACK_TOOL, "args": {"question": question}, "fallback": True, "reason": reason}

def parse_decision(raw: str, question: str) -> dict:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return fallback(question, f"router returned invalid JSON: {e}")

    tool = data.get("tool") if isinstance(data, dict) else None
    if tool not in TOOLS:
        return fallback(question, f"unknown tool: {tool!r}")

    given_args = data.get("args") or {}
    if not isinstance(given_args, dict):
        given_args = {}
    args = {
        k: given_args[k].strip() for k in TOOLS_ARGS[tool] if isinstance(given_args.get(k), str) and given_args[k].strip()
    }

    if tool == "timeline" and not (args.get("from_title") or args.get("to_title")):
        return fallback(question, "timeline without a title")
    if tool == "character_lookup" and "name" not in args:
        return fallback(question, "character_lookup without a name")
    if tool == "lore_search":
        args = {"question": question}
    return {"tool": tool, "args": args, "fallback": False, "reason": ""}

def run(decision: dict, question: str) -> list:
    try:
        return TOOLS[decision["tool"]](**decision["args"])
    except Exception as e:
        log.warning("tool %s failed with args %s: %r; falling back to lore_search",
                    decision["tool"], decision["args"], e)
        return lore_search(question)



def route(question: str) -> dict:
    try:
        raw = ask_router(question)
    except (httpx.HTTPError, KeyError) as e:
        return fallback(question, f"router call failed: {e}")
    return parse_decision(raw, question)


if __name__ == "__main__":
    import sys
    decision = route(" ".join(sys.argv[1:]))
    print(json.dumps(decision, indent=2))