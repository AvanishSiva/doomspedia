
import argparse
from functools import lru_cache
import os, re, sys
from load import COLLECTION, get_client, VECTOR_SIZE
from qdrant_client.models import Filter, FieldCondition, MatchValue, Range, FusionQuery, Fusion, Prefetch, SparseVector
from load_v2 import BM25_MODEL, COLLECTION_V2, DENSE, SPARSE
from fastembed import SparseTextEmbedding, TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

from collections import Counter
MAX_PER_SECTION = 2

QUERY_PREFIX = "search_query: "
TOP_K = 5
PREFETCH_K = 20 

MODEL_THREADS = int(os.environ.get("MODEL_THREADS") or os.cpu_count() or 1)

RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
# 30, not 50: the same retrieval eval (hit@5 93.3%, MRR 0.793 vs 0.787) at about half the rerank time,
# which is most of a lore answer's latency on Lambda. 20 drops hit@5 to 90.0%.
RERANK_CANDIDATES = int(os.environ.get("RERANK_CANDIDATES", "30"))

@lru_cache(maxsize=1)
def rerank_model() -> TextCrossEncoder:
    return TextCrossEncoder(model_name=RERANK_MODEL, threads=MODEL_THREADS)

DENSE_MODEL = "nomic-ai/nomic-embed-text-v1.5" 
@lru_cache(maxsize=1)
def dense_model() -> TextEmbedding:
    return TextEmbedding(model_name=DENSE_MODEL, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"), threads=MODEL_THREADS)

def embed_question_dense(question: str) -> list[float]:
        vector = next(iter(dense_model().embed([QUERY_PREFIX + question]))).tolist()
        if len(vector) != VECTOR_SIZE:
            raise ValueError(f"Expected {VECTOR_SIZE}-dim vector, got {len(vector)}.")
        return vector

    # OLD QUESTOIN EMBEDDING CODE USING OLLAMA API,
    # ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    # response = httpx.post(
    #     f"{ollama_url}/api/embed",
    #     json={"model": EMBED_MODEL, "input": [QUERY_PREFIX + question]},
    #     timeout=20
    # )
    # response.raise_for_status()
    # embeddings = response.json()["embeddings"][0]

    # if len(embeddings) != VECTOR_SIZE:
    #     raise ValueError(f"Expected {VECTOR_SIZE}-dim vector, got {len(embeddings)}.")    
    # return embeddings

ALT_WORDS = re.compile(r"what if|alternate|variant|multiverse|universe|zombie", re.I)

def wants_alt_universe(question: str) -> bool:
    return bool(ALT_WORDS.search(question))

def built_query_filter(before: int | None, after: int | None, include_alt: bool = False) -> Filter | None:
    must, must_not = [], []
    if before is not None or after is not None:
        must.append(FieldCondition(key ="release_order", range = Range(lte=before, gte=after)))
    if not include_alt:
        must_not.append(FieldCondition(key="alt_universe", match=MatchValue(value=True)))
    if not must and not must_not:
        return None
    return Filter(must=must, must_not=must_not)

def search_dense(question: str, before: int | None = None, limit: int = TOP_K, after: int | None = None) -> list:
    client = get_client()

    return client.query_points(
        collection_name=COLLECTION_V2,
        query = embed_question_dense(question),
        query_filter=built_query_filter(before, after, wants_alt_universe(question)),
        limit = limit,
        using = DENSE,
        with_payload = True
    ).points

@lru_cache(maxsize=1)
def bm25_model() -> SparseTextEmbedding:
    return SparseTextEmbedding(model_name=BM25_MODEL, threads=MODEL_THREADS)


def embed_question_sparse(question: str) -> SparseVector:
    s = next(iter(bm25_model().query_embed(question)))
    return SparseVector(indices=s.indices.tolist(), values=s.values.tolist())

def search_hybrid(question: str, before: int | None = None, limit: int = TOP_K, after: int | None = None) -> list:
    client = get_client()

    filter = built_query_filter(before, after, wants_alt_universe(question))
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

def search(question: str, before: int | None = None, limit: int = TOP_K, mode: str = "dense", after: int | None = None) -> list:

    if mode == "hybrid":
        return search_hybrid(question, before, limit, after=after)
    if mode == "rerank":
        return search_rerank(question, before, limit, after=after, diverse=False)
    if mode == "rerank_div":
        return search_rerank(question, before, limit,after=after, diverse=True)
    else:
        return search_dense(question, before, limit, after=after)

def rerank_text(payload: dict) -> str:
    return payload.get("text", "").strip()

def search_rerank(question: str, before: int | None = None, limit: int = TOP_K, after: int | None = None, diverse: bool = False) -> list:
    candidates = search_dense(question, before, limit=max(RERANK_CANDIDATES, limit), after=after)
    if not candidates:
        return []

    scores = list(rerank_model().rerank(question, [rerank_text(h.payload) for h in candidates]))
    ranked = sorted(zip(candidates, scores), key=lambda pair: pair[1], reverse=True)
    top = diversify(ranked, limit) if diverse else ranked[:limit]
    return [hit.model_copy(update={"score": score}) for hit, score in top]
    

def main() -> None:
    parser = argparse.ArgumentParser(description="Search Doomespedia: ")
    parser.add_argument("question", help="Question to ask the model")
    parser.add_argument("--before", type=int, metavar="N", help="only chunks with release_order <= N")
    parser.add_argument("--after", type=int, metavar="N", help="only chunks with release_order >= N")
    parser.add_argument("--mode", choices=["dense", "hybrid", "rerank", "rerank_div"], default= "dense", help="search mode: dense or sparse (default: dense)")
    args = parser.parse_args()

    hits = search(args.question, args.before, mode=args.mode, after=args.after)
    if not hits:
        print("No results found.")
        return

    for rank, hit in enumerate(hits, start=1):
        p = hit.payload
        print(f"{rank}. {hit.score:.3f}  {p.get('text', '?')}")
        print(f"   release_order={p.get('release_order', '?')}  {p.get('source_url', '?')}")

def section_key(payload: dict) -> tuple:
    return (payload.get("page_title", ""), payload.get("section_heading", ""))

def diversify(ranked: list, limit: int, max_per: int = MAX_PER_SECTION) -> list:
    counts = Counter()
    kept =[]
    for hit, score in ranked:
        key = section_key(hit.payload)
        if counts[key] >= max_per:
            continue
        counts[key] += 1
        kept.append((hit, score))
        if len(kept) == limit:
            break
    return kept
if __name__ == "__main__":
    main()