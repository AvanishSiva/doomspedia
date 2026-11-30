
import argparse
import os, sys
from load import COLLECTION, get_client, COLLECTION, EMBED_MODEL, VECTOR_SIZE
from qdrant_client.models import Filter, FieldCondition, Range
import httpx

QUERY_PREFIX = "search_query: "
TOP_K = 5

def embed_question(question: str) -> list[float]:
    ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    response = httpx.post(
        f"{ollama_url}/api/embed",
        json={"model": EMBED_MODEL, "input": [QUERY_PREFIX + question]},
        timeout=20
    )
    response.raise_for_status()
    embeddings = response.json()["embeddings"][0]

    if len(embeddings) != VECTOR_SIZE:
        sys.exit(f"Expected {VECTOR_SIZE}-dim vector, got {len(embeddings)}.")
    return embeddings

def built_query_filter(before: int | None) -> Filter | None:
    if before is None:
        return None

    return Filter(
        must = [
            FieldCondition(key ="release_order", range = Range(lte=before))
        ]
    )



def search(question: str, before: int | None = None, limit: int = TOP_K ):
    client = get_client()

    return client.query_points(
        collection_name=COLLECTION,
        query = embed_question(question),
        query_filter=built_query_filter(before),
        limit = limit,
        with_payload = True
    ).points


def main() -> None:
    parser = argparse.ArgumentParser(description="Search Doomespedia: ")
    parser.add_argument("question", help="Question to ask the model")
    parser.add_argument("--before", type=int, metavar="N", help="only chunks with release_order <= N")
    args = parser.parse_args()

    hits = search(args.question, args.before)
    if not hits:
        print("No results found.")
        return

    for rank, hit in enumerate(hits, start=1):
        p = hit.payload
        print(f"{rank}. {hit.score:.3f}  {p.get('text', '?')}")
        print(f"   release_order={p.get('release_order', '?')}  {p.get('source_url', '?')}")



if __name__ == "__main__":
    main()