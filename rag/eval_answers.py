"""Answer a fixed set of golden v2 questions end to end and record quality inputs, latency and cost.

    LLM_PROVIDER=ollama    python eval_answers.py
    LLM_PROVIDER=anthropic python eval_answers.py

Writes results/answers_<provider>.jsonl (one row per question) and prints a summary.
Judge correctness by reading the answers next to golden v2's expected answer.
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import llm
from graph import ask

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "eval" / "golden_v2.jsonl"
RESULTS = ROOT / "data" / "eval" / "results"
# 4 lore, 3 timeline, 3 character, chosen to cover each route and the known hard cases (q011, q031).
DEFAULT_IDS = ["q009", "q010", "q011", "q031", "q015", "q033", "q038", "q004", "q039", "q040"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Answer golden questions and record latency and cost")
    parser.add_argument("--ids", nargs="*", default=DEFAULT_IDS)
    args = parser.parse_args()

    golden = {q["id"]: q for q in map(json.loads, GOLDEN.read_text(encoding="utf-8").splitlines()) if q}
    ask("Who is Thor?")  # warm-up: model load and prompt cache, not timed
    rows = []
    for qid in args.ids:
        q = golden[qid]
        llm.reset_usage()
        t0 = time.perf_counter()
        r = ask(q["question"])
        ms = round((time.perf_counter() - t0) * 1000)
        usage = llm.total_usage()
        rows.append({
            "id": qid, "question": q["question"], "expected": q.get("answer"),
            "route_label": q.get("route"), "route": r["route"], "answer": r["answer"],
            "citations": [c["page_title"] for c in r["citations"]], "dont_know": r["dont_know"],
            "invalid_citations": r["invalid_citations"], "timings": {**r["timings"], "wall_ms": ms}, "usage": usage,
        })
        print(f"{qid} {r['route']:<9} {ms:>6} ms  ${usage['cost_usd']:.5f}  {r['answer'][:90]!r}", flush=True)

    out = RESULTS / f"answers_{llm.PROVIDER}.jsonl"
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    walls = [r["timings"]["wall_ms"] for r in rows]
    costs = [r["usage"]["cost_usd"] for r in rows]
    print(f"\nprovider={llm.PROVIDER} model={llm.MODEL}  n={len(rows)}")
    print(f"p50 {statistics.median(walls)} ms   max {max(walls)} ms")
    print(f"$ per Ask: mean {statistics.mean(costs):.5f}   max {max(costs):.5f}")
    print(f"routes correct: {sum(r['route'] == r['route_label'] for r in rows)}/{len(rows)}   "
          f"I don't know: {sum(r['dont_know'] for r in rows)}   invalid citations: {sum(bool(r['invalid_citations']) for r in rows)}")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
