import json
import math
from pathlib import Path
from key_terms import same_key_terms

from search import embed_question_dense

ROOT = Path(__file__).resolve().parent.parent

PAIRS = ROOT / "data" / "cache_pairs.jsonl"
OUT = ROOT / "data" / "eval" / "results" / "cache_threshold.txt"
MARGIN = 0.005
FLOOR = 0.85  


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def main():
    pairs = [json.loads(line) for line in PAIRS.open(encoding="utf-8") if line.strip()]
    cache: dict[str, list[float]] = {}

    def vector_for(text: str) -> list[float]:
        if text not in cache:
            cache[text] = embed_question_dense(text)
        return cache[text]
    for p in pairs:
        p["sim"] = cosine_similarity(vector_for(p["a"]), vector_for(p["b"]))
        p["guard"] = same_key_terms(p["a"], p["b"])

    hits = sorted((pair for pair in pairs if pair["should_hit"]), key=lambda p: p["sim"])
    misses = sorted((p for p in pairs if not p["should_hit"]), key=lambda p: p["sim"], reverse=True)

    lines = ["Should hit (lowest first):"]
    lines += [f"  {p['sim']:.4f}  {'key terms ok ' if p['guard'] else 'key terms DIFF'}  {p['id']}  {p['a']!r} ~ {p['b']!r}" for p in hits]
    lines += ["", "Must not hit (highest first):"]
    lines += [f"  {p['sim']:.4f}  {'key terms ok ' if p['guard'] else 'key terms DIFF'}  {p['id']}  {p['a']!r} ~ {p['b']!r}" for p in misses]
    
    through = [p for p in misses if p["guard"]]           
    threshold = round(max(FLOOR, through[0]["sim"] + MARGIN if through else 0), 3)
    caught = [p for p in hits if p["guard"] and p["sim"] >= threshold]
    cosine_only = round(misses[0]["sim"] + MARGIN, 3)
    cosine_only_caught = [p for p in hits if p["sim"] >= cosine_only]


    lines += [
        "",
        f"Cosine only:            threshold {cosine_only} catches {len(cosine_only_caught)}/{len(hits)} paraphrases",
        f"Near-misses past key-term check: {len(through)}/{len(misses)}",
        f"Threshold:              {threshold}  (max of {FLOOR} and highest near-miss past the check + {MARGIN})",
        f"Paraphrases that hit:   {len(caught)}/{len(hits)}  (cosine >= threshold AND same key terms)",
        f"Near-misses that hit:   0/{len(misses)}",
    ]
    report = "\n".join(lines)
    print(report)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(f"{threshold}\n\n" + "\n".join(f"# {l}" for l in lines) + "\n", encoding="utf-8")
    print(f"\nSaved to {OUT}")


if __name__ == "__main__":
    main()
