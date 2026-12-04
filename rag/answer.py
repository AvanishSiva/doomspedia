import argparse
from functools import lru_cache
import os
import re
from pathlib import Path

import httpx, time

from search import search

LLM_MODEL = os.environ.get("LLM_MODEL", "qwen2.5:7b")
DONT_KNOW = "I don't know based on the provided sources."
CITATION = re.compile(r"\[(\d+)\]")

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
PROMPT_VERSION = os.environ.get("PROMPT_VERSION", "answers_v1")
DEFAULT_MODE = "rerank_div"

SYSTEM_MESSAGE = "You are a careful assistant that answers only from the sources you are given."

@lru_cache(maxsize=1)
def load_prompt(version: str) -> str:
    return (PROMPTS_DIR / f"{version}.txt").read_text(encoding="utf-8")



def format_hits(hits) -> str:
    blocks = []
    for n, hit in enumerate(hits, start=1):
        p = hit.payload
        header = " > ".join(x for x in (p.get("page_title"), p.get("section_heading")) if x)
        blocks.append(f"[{n}] {header}\n{p.get('text', '')}")
    return "\n\n".join(blocks)

def ask_llm(question: str, context: str) -> str:

    prompt = load_prompt(PROMPT_VERSION).format(sources=context, question=question, dont_know=DONT_KNOW)

    ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    response = httpx.post(
        f"{ollama_url}/api/chat",
        json = {
            "model" : LLM_MODEL,
            "stream": False,
            "options": {
                "temperature": 0.0,
            },
            "messages": [
                {"role": "system", "content": SYSTEM_MESSAGE},
                {"role": "user", "content": prompt}
            ]

        },
        timeout=300
    )
    response.raise_for_status()
    return response.json()["message"]["content"].strip()

def map_citations(text: str, hits) -> tuple[list[dict], list[int]]:
    cited, invalid = [], []
    for n in dict.fromkeys(int(m) for m in CITATION.findall(text)): 
        if 1 <= n <= len(hits):
            p = hits[n - 1].payload
            cited.append({"n": n, "page_title": p.get("page_title"), "source_url": p.get("source_url")})
        else:
            invalid.append(n)
    return cited, invalid

def answer(question: str, before: int | None = None, mode: str = "rerank_div", after: int | None = None) -> dict:

    t0 = time.perf_counter()
    hits = search(question, limit=5, before=before, mode=mode, after=after)
    retieve_latency = round((time.perf_counter() - t0) * 1000)

    if not hits:
        return {"answer": DONT_KNOW, "citations": [], "invalid_citations": [], "dont_know": True, "hits": [], "latencies": {"retrieval_ms": retieve_latency, "llm_ms": 0}}

    t1 = time.perf_counter()
    text = ask_llm(question, format_hits(hits))
    llm_latency = round((time.perf_counter() - t1) * 1000)
    dont_know = DONT_KNOW.lower() in text.lower()
    citation, invalid_citation = ([],[]) if dont_know else map_citations(text, hits)
    return {
        "answer": text,
        "citations": citation,
        "invalid_citations": invalid_citation,
        "dont_know": dont_know,
        "hits": hits,
        "latencies": {"retrieval_ms": retieve_latency, "llm_ms": llm_latency}
    }



def main():
    parser = argparse.ArgumentParser(description="Search Doomespedia: ")
    parser.add_argument("question", help="Question to ask the model")
    parser.add_argument("--before", type=int, metavar="N", help="only chunks with release_order <= N")
    parser.add_argument("--after", type=int, metavar="N", help="only chunks with release_order >= N")
    parser.add_argument("--mode", choices=["dense", "hybrid", "rerank", "rerank_div"], default= DEFAULT_MODE, help="search mode: dense or sparse (default: dense)")
    args = parser.parse_args()

    result = answer(args.question, args.before, mode=args.mode, after=args.after)

    print(f"\n=== Answer ===\n")
    print(result["answer"])
    if result["citations"]:
        print("\nSources:")
        for c in result["citations"]:
            print(f"  [{c['n']}] {c['page_title']} - {c['source_url']}")
    if result["invalid_citations"]:
        print(f"\nWarning: cited sources that don't exist: {result['invalid_citations']}")
    if not result["citations"] and not result["dont_know"]:
        print("\nWarning: answer has no citations.")





if __name__ == "__main__":
    main()