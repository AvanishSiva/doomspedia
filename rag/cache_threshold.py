import json
import math
import sys
from pathlib import Path

from cache import normalise, same_question
from llm import MODEL, PROVIDER, reset_usage, total_usage
from search import embed_question_dense

ROOT = Path(__file__).resolve().parent.parent
PAIRS = ROOT / "data" / "cache_pairs.jsonl"
OUT = ROOT / "data" / "eval" / "results" / "cache_threshold.txt"
GRID = [0.70, 0.75, 0.80, 0.85, 0.90]  # below 0.70 the LLM would be checking unrelated questions


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def served(p: dict, t: float) -> bool:
    return p["exact"] or (p["sim"] >= t and p["llm"])


def main():
    pairs = [json.loads(line) for line in PAIRS.open(encoding="utf-8") if line.strip()]
    vectors: dict[str, list[float]] = {}

    def vector_for(text: str) -> list[float]:
        if text not in vectors:
            vectors[text] = embed_question_dense(text)
        return vectors[text]

    reset_usage()
    for p in pairs:
        p["sim"] = cosine_similarity(vector_for(p["a"]), vector_for(p["b"]))
        p["exact"] = normalise(p["a"]) == normalise(p["b"])
        p["llm"] = same_question(p["a"], p["b"])  # cached question a, asked question b
    usage = total_usage()

    hits = sorted((p for p in pairs if p["should_hit"]), key=lambda p: p["sim"])
    misses = sorted((p for p in pairs if not p["should_hit"]), key=lambda p: p["sim"], reverse=True)

    def row(p):
        level = "exact" if p["exact"] else ("llm yes" if p["llm"] else "llm no ")
        return f"  {p['sim']:.4f}  {level:7}  {p['id']}  {p['a']!r} ~ {p['b']!r}"

    lines = [f"Provider: {PROVIDER} ({MODEL})", "", "Should hit (lowest cosine first):"]
    lines += [row(p) for p in hits]
    lines += ["", "Must not hit (highest cosine first):"]
    lines += [row(p) for p in misses]

    lines += ["", "Threshold   paraphrases served   near-misses served"]
    safe = []
    for t in GRID:
        good = sum(served(p, t) for p in hits)
        bad = [p["id"] for p in misses if served(p, t)]
        lines.append(f"  {t:.2f}      {good:2}/{len(hits)}                {len(bad)}/{len(misses)}  {' '.join(bad)}")
        if not bad:
            safe.append(t)

    llm_wrong_yes = [p["id"] for p in misses if p["llm"]]
    llm_wrong_no = [p["id"] for p in hits if not p["llm"]]
    exact_leaks = [p["id"] for p in misses if p["exact"]]
    lines += [
        "",
        f"LLM check alone (no cosine):  says 'same' on {len(llm_wrong_yes)}/{len(misses)} near-misses {llm_wrong_yes}, "
        f"misses {len(llm_wrong_no)}/{len(hits)} paraphrases {llm_wrong_no}",
        f"Exact level alone (cache-only mode): {sum(p['exact'] for p in hits)}/{len(hits)} paraphrases, "
        f"{len(exact_leaks)}/{len(misses)} near-misses {exact_leaks}",
        f"LLM checks: {usage['calls']} calls, ${usage['cost_usd']:.5f} "
        f"(${usage['cost_usd'] / max(usage['calls'], 1):.6f} per check)",
    ]

    if not safe:
        lines.append("No threshold on the grid serves 0 near-misses: fix the prompt before shipping.")
        print("\n".join(lines))
        sys.exit(1)

    threshold = safe[0]
    lines.append(f"Threshold: {threshold}  (lowest on {GRID} that serves 0 near-misses)")
    report = "\n".join(lines)
    print(report)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(f"{threshold}\n\n" + "\n".join(f"# {l}" for l in lines) + "\n", encoding="utf-8")
    print(f"\nSaved to {OUT}")


if __name__ == "__main__":
    main()
