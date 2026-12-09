import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from qdrant_client.models import Distance, FieldCondition, Filter, MatchValue, PointStruct, VectorParams

from key_terms import same_key_terms
from load import VECTOR_SIZE, get_client
from search import embed_question_dense

CACHE_COLLECTION = "answer_cache"
THRESHOLD_FILE = Path(__file__).resolve().parent.parent / "data" / "eval" / "results" / "cache_threshold.txt"
CANDIDATES = 5 


@lru_cache(maxsize=1)
def threshold() -> float:
    return float(THRESHOLD_FILE.read_text(encoding="utf-8").splitlines()[0])


def ensure_cache_collection() -> None:
    client = get_client()
    if not client.collection_exists(CACHE_COLLECTION):
        client.create_collection(
            CACHE_COLLECTION,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )


def after_key(after: int | None) -> int:
    """`after` as an int for filtering: 0 means no watch point (after itself is always >= 1)."""
    return after or 0

def lookup(question: str, after: int | None) -> tuple[dict | None, list[float]]:
    """Return (cached payload or None, the question's vector). The vector is reused by store()."""
    vector = embed_question_dense(question)
    hits = get_client().query_points(
        CACHE_COLLECTION,
        query=vector,
        query_filter=Filter(must=[FieldCondition(key="after_key", match=MatchValue(value=after_key(after)))]),
        score_threshold=threshold(),
        limit=CANDIDATES,
        with_payload=True,
    ).points
    for hit in hits:  
        if same_key_terms(question, hit.payload["question"]):
            return {**hit.payload, "similarity": hit.score}, vector
    return None, vector

def cache_id(question: str, after: int | None) -> str:
    """Same question + same watch point -> same id, so asking twice overwrites instead of duplicating."""
    normalised = " ".join(question.lower().split())
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{after_key(after)}|{normalised}"))

def store(question: str, after: int | None, vector: list[float], answer: str, citations: list, tool: str) -> None:
    get_client().upsert(CACHE_COLLECTION, points=[PointStruct(
        id=cache_id(question, after),
        vector=vector,
        payload={
            "question": question,
            "after_key": after_key(after),
            "answer": answer,
            "citations": citations,
            "tool": tool,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )])


