
import argparse, json
from pathlib import Path
from collections import defaultdict
import statistics, time

from search import search

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "eval" / "golden_v1.jsonl"
K =5

def load_questions(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]

def first_hit_rank(expected: set, retrieved: list[str]) -> int | None:
    for rank, page_title in enumerate(retrieved, start=1):
        if page_title in expected:
            return rank
    return None

def score(rank: list[int | None]) -> tuple[float, float]:
    n = len(rank)
    hits = sum(1 for r in rank if r is not None)
    mrr = sum(1 / r for r in rank if r is not None) / n
    return hits / n, mrr


def print_breakdown(title: str, results, key) -> None:
    groups = defaultdict(list)
    for q, rank, _ in results:
        groups[key(q)].append(rank)

    print(f"\n=== By {title} ===")
    print(f"{title:<15} {'n':>3} {'hit@' + str(K):>7} {'MRR':>6}")
    for name in sorted(groups, key=str):
        hit, mrr = score(groups[name])
        print(f"{str(name):<15} {len(groups[name]):>3} {hit:>7.1%} {mrr:>6.3f}")


def main():
    parser = argparse.ArgumentParser(description="Score retrieval: ")
    parser.add_argument("--file", type=Path, default=GOLDEN)
    parser.add_argument("--mode", choices=["dense", "hybrid", "rerank", "rerank_div"], default= "dense", help="search mode: dense or sparse (default: dense)")
    parser.add_argument("--k", type=int, default=5)

    args = parser.parse_args()

    questions = load_questions(args.file)
    results = []

    K = args.k
    latencies = []

    for i, q in enumerate(questions, start=1):
        t0 = time.perf_counter()

        question = q["question"]
        hits = search(question, limit=K, mode=args.mode)
        retrieved = [h.payload.get("page_title", "?") for h in hits]
        rank = first_hit_rank(set(q["expected_pages"]), retrieved)
        results.append((q, rank, retrieved))
        print(f"[{i}/{len(questions)}] {q['id']} {'hit @' + str(rank) if rank else 'MISS'}")

        latencies.append(time.perf_counter() - t0)

    print(f"p50 latency: {statistics.median(latencies) * 1000:.0f} ms")

    overall_hits, overall_mrr = score([r for _, r, _ in results])
    print(f"\n=== Overall ({len(results)} questions) ===")
    print(f"hit@{K}: {overall_hits:.1%}   MRR@{K}: {overall_mrr:.3f}")


    print_breakdown("category", results, key=lambda q: q["category"])
    print_breakdown("typo", results, key=lambda q: q.get("typo", False))

    misses = [(q, retrieved) for q, rank, retrieved in results if rank is None]
    print(f"\n=== Misses ({len(misses)}) ===")
    for q, retrieved in misses:
        print(f"{q['id']} [{q['category']}] {q['question']}")
        print(f"   expected: {q['expected_pages']}")
        print(f"   got:      {retrieved}")


if __name__ == "__main__":
    main()