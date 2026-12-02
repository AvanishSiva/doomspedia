import json
import sys

from load import CHUNKS_PATH
from search import search

GOLDEN = CHUNKS_PATH.parent.parent / "eval" / "golden_v1.jsonl"
IDS = sys.argv[1:] or ["q001", "q003", "q009", "q011", "q015", "q017", "q023", "q029"]

questions = {q["id"]: q for q in map(json.loads, GOLDEN.open(encoding="utf-8"))}

for qid in IDS:
    q = questions[qid]
    print(f"\n{'=' * 80}\n{qid} [{q['category']}] {q['question']}")
    print(f"answer:   {q['answer']}")
    print(f"expected: {q['expected_pages']}")
    for mode in ("dense", "rerank"):
        print(f"\n  --- {mode} ---")
        for rank, hit in enumerate(search(q["question"], limit=5, mode=mode), start=1):
            snippet = hit.payload.get("text", "").replace("\n", " ")[:160]
            print(f"  {rank}. [{hit.payload.get('page_title')}] {snippet}")