
import argparse
from functools import lru_cache
import os, sys
from load import COLLECTION, get_client, EMBED_MODEL, VECTOR_SIZE
from qdrant_client.models import Filter, FieldCondition, Range, FusionQuery, Fusion, Prefetch, SparseVector
import httpx
from load_v2 import BM25_MODEL, COLLECTION_V2, DENSE, SPARSE
from fastembed import SparseTextEmbedding

QUERY_PREFIX = "search_query: "
TOP_K = 5
PREFETCH_K = 20 

def embed_question_dense(question: str) -> list[float]:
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

def search_dense(question: str, before: int | None = None, limit: int = TOP_K) -> list:
    client = get_client()

    return client.query_points(
        collection_name=COLLECTION_V2,
        query = embed_question_dense(question),
        query_filter=built_query_filter(before),
        limit = limit,
        using = DENSE,
        with_payload = True
    ).points

@lru_cache(maxsize=1)
def bm25_model() -> SparseTextEmbedding:
    return SparseTextEmbedding(model_name=BM25_MODEL)


def embed_question_sparse(question: str) -> SparseVector:
    s = next(iter(bm25_model().query_embed(question)))
    return SparseVector(indices=s.indices.tolist(), values=s.values.tolist())

def search_hybrid(question: str, before: int | None = None, limit: int = TOP_K) -> list:
    client = get_client()

    filter = built_query_filter(before)
    return client.query_points(
        collection_name=COLLECTION_V2,
        limit = limit,
        with_payload = True,
        prefetch=[
            Prefetch(query = embed_question_dense(question), using = DENSE, filter=filter, limit = max(PREFETCH_K, limit)),
            Prefetch(query = embed_question_sparse(question), using = SPARSE, filter=filter, limit = max(PREFETCH_K, limit))
        ],
        query = FusionQuery(fusion=Fusion.RRF)
    ).points

def search(question: str, before: int | None = None, limit: int = TOP_K, mode: str = "hybrid") -> list:

    if mode == "hybrid":
        return search_hybrid(question, before, limit)
    else:
        return search_dense(question, before, limit)
    

def main() -> None:
    parser = argparse.ArgumentParser(description="Search Doomespedia: ")
    parser.add_argument("question", help="Question to ask the model")
    parser.add_argument("--before", type=int, metavar="N", help="only chunks with release_order <= N")
    parser.add_argument("--mode", choices=["dense", "hybrid"], default= "dense", help="search mode: dense or sparse (default: dense)")
    args = parser.parse_args()

    hits = search(args.question, args.before, mode=args.mode)
    if not hits:
        print("No results found.")
        return

    for rank, hit in enumerate(hits, start=1):
        p = hit.payload
        print(f"{rank}. {hit.score:.3f}  {p.get('text', '?')}")
        print(f"   release_order={p.get('release_order', '?')}  {p.get('source_url', '?')}")



if __name__ == "__main__":
    main()