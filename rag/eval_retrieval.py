
import argparse, json
from pathlib import Path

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

def main():
    parser = argparse.ArgumentParser(description="Score retrieval: ")
    parser.add_argument("--file", type=Path, default=GOLDEN)
    args = parser.parse_args()

    questions = load_questions(args.file)
    results = []

    for i, q in enumerate(questions, start=1):
        question = q["question"]
        hits = search(question, limit=K)
        retrieved = [h.payload.get("page_title", "?") for h in hits]
        rank = first_hit_rank(set(q["expected_pages"]), retrieved)
        results.append((q, rank, retrieved))
        print(f"[{i}/{len(questions)}] {q['id']} {'hit @' + str(rank) if rank else 'MISS'}")



if __name__ == "__main__":
    main()