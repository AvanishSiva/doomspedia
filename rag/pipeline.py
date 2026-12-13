
import argparse
import time

from answer import DONT_KNOW, ask_llm, format_hits, map_citations
from router import route, TOOL_TO_ROUTE
from tools import character_lookup, lore_search, timeline
import logging

log = logging.getLogger("pipeline")

def fetch_hits(tool: str, args: dict, question: str, after: int | None = None) -> list:
    try:
        if tool == "lore_search":
            return lore_search(question, after=after)
        elif tool == "timeline":
            return timeline(**args)
        elif tool == "character_lookup":
            return character_lookup(args["name"], question = question)
        elif tool == "out_of_scope":
            return []
        else:
            raise ValueError(f"unknown tool: {tool!r}")
    except Exception as e:
        log.warning("tool %s failed with args %s: %r; falling back to lore_search", tool, args, e)
        return lore_search(question, after=after)

OUT_OF_SCOPE = ("Doomspedia only answers questions about the Marvel Cinematic Universe: its films, series "
                "and characters. Try asking about one of those.")


def write_answer(question: str, hits: list, out_of_scope: bool = False) -> dict:
    if out_of_scope:  # dont_know, so it's never cached
        return {"answer": OUT_OF_SCOPE, "citations": [], "invalid_citations": [], "dont_know": True}
    if not hits:
        return {"answer": DONT_KNOW, "citations": [], "invalid_citations": [], "dont_know": True}

    text = ask_llm(question, format_hits(hits))
    if DONT_KNOW.lower() in text.lower():
        return {"answer": DONT_KNOW, "citations": [], "invalid_citations": [], "dont_know": True}

    citations, invalid_citation = map_citations(text, hits)
    return {"answer": text, "citations": citations, "invalid_citations": invalid_citation, "dont_know": False}
    

def ask(question: str, after: int | None = None) -> dict:
    start = time.perf_counter()

    t0 = time.perf_counter()
    decision = route(question)
    route_ms = round((time.perf_counter() - t0) * 1000)

    t1 = time.perf_counter()
    hits = fetch_hits(decision["tool"], decision["args"], question, after=after)
    retrieve_ms = round((time.perf_counter() - t1) * 1000)

    t2 = time.perf_counter()
    result = write_answer(question, hits, out_of_scope=decision["tool"] == "out_of_scope")
    generate_ms = round((time.perf_counter() - t2) * 1000)

    return {
        "question": question,
        "after": after,
        "route": TOOL_TO_ROUTE[decision["tool"]],
        "args": decision["args"],
        "fallback": decision["fallback"],
        "hits": hits,
        **result,
        "timings": {"route_ms": route_ms, "retrieve_ms": retrieve_ms,
                    "generate_ms": generate_ms, "total_ms": round((time.perf_counter() - start) * 1000)},
    }

def print_result(r: dict) -> None:
    print(f"route: {r['route']}  args: {r['args']}" + ("  (fallback)" if r["fallback"] else ""))
    print(f"\n{r['answer']}")
    if r["citations"]:
        print("\nSources:")
        for c in r["citations"]:
            print(f"  [{c['n']}] {c['page_title']} - {c['source_url']}")
    if r["invalid_citations"]:
        print(f"\nWarning: cited sources that don't exist: {r['invalid_citations']}")
    print(f"\ntimings: {r['timings']}")



def main() -> None:
    parser = argparse.ArgumentParser(description="Search Doomespedia: ")
    parser.add_argument("question")
    parser.add_argument("--after", type=int, metavar="N", help="lore only: chunks with release_order >= N")
    args = parser.parse_args()

    print_result(ask(args.question, after=args.after))


if __name__ == "__main__":
    main()