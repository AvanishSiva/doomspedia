"""Answer cache, two levels.

    1. Exact:    the normalised wording matches (case, punctuation and filler words ignored).
                 A lookup by point id: no LLM, so it still works in 8.5's cache-only mode.
    2. Semantic: the nearest cached questions above the cosine threshold, each confirmed by a
                 small LLM check (same_question). Embeddings measure topic, not meaning:
                 "Who killed Thanos?" vs "Who did Thanos kill?" is cosine 0.96, so cosine alone
                 can't decide. Skipped when verify=False (cache-only mode).

The threshold comes from data/eval/results/cache_threshold.txt (written by cache_threshold.py).
"""
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from qdrant_client.models import Distance, FieldCondition, Filter, MatchValue, PointStruct, VectorParams

from llm import LLM_ERRORS, LLMRefused, chat
from load import VECTOR_SIZE, get_client
from search import embed_question_dense

log = logging.getLogger("cache")

CACHE_COLLECTION = "answer_cache"
THRESHOLD_FILE = Path(__file__).resolve().parent.parent / "data" / "eval" / "results" / "cache_threshold.txt"
PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "same_question_v1.txt"
CANDIDATES = 5
MAX_CHECKS = 2  # LLM checks per lookup at most: bounds the added latency (~0.6 s each on Haiku)

# Filler words dropped before the exact match. Question words (who, why, how...) are kept on
# purpose: "Why did Thanos want the stones?" and "How did..." are different questions.
FILLER = set("""a an the is are was were be been do does did of in on at to
                tell me about please can could you i should need know""".split())

SAME_SCHEMA = {
    "type": "object",
    "properties": {"same": {"type": "boolean"}},
    "required": ["same"],
    "additionalProperties": False,
}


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


def normalise(question: str) -> str:
    """Lowercase, no punctuation, no filler words; numbers kept. 'Who is Shuri?' -> 'who shuri'."""
    text = re.sub(r"['\u2019]s\b", "", question.lower())
    words = re.findall(r"[a-z0-9]+", text)
    return " ".join(w for w in words if w not in FILLER)


def cache_id(question: str, after: int | None) -> str:
    """Same normalised question + same watch point -> same id: the exact level is a lookup by id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{after_key(after)}|{normalise(question)}"))


@lru_cache(maxsize=1)
def same_question_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8").strip()


def same_question(cached: str, asked: str) -> bool:
    """LLM check: can the answer cached for `cached` be shown for `asked`? Any failure means no."""
    try:
        text, _ = chat(same_question_prompt(),
                       [{"role": "user", "content": f"A: {cached}\nB: {asked}"}], schema=SAME_SCHEMA)
        return json.loads(text)["same"] is True
    except (*LLM_ERRORS, LLMRefused, ValueError, KeyError, TypeError) as e:
        log.warning("same_question check failed, treating as different: %r", e)
        return False


def as_hit(point, match: str, similarity: float | None) -> dict:
    return {**point.payload, "match": match, "similarity": similarity}


def lookup(question: str, after: int | None, verify: bool = True) -> tuple[dict | None, list[float] | None]:
    """Return (cached payload or None, the question's vector for store()).

    verify=False is cache-only mode (8.5): exact matches only, no LLM call.
    """
    client = get_client()
    exact = client.retrieve(CACHE_COLLECTION, ids=[cache_id(question, after)], with_payload=True)
    if exact:
        return as_hit(exact[0], "exact", None), None

    vector = embed_question_dense(question)
    if not verify:
        return None, vector

    hits = client.query_points(
        CACHE_COLLECTION,
        query=vector,
        query_filter=Filter(must=[FieldCondition(key="after_key", match=MatchValue(value=after_key(after)))]),
        score_threshold=threshold(),
        limit=CANDIDATES,
        with_payload=True,
    ).points
    for hit in hits[:MAX_CHECKS]:
        if same_question(hit.payload["question"], question):
            return as_hit(hit, "semantic", hit.score), vector
    return None, vector


def store(question: str, after: int | None, vector: list[float] | None, answer: str, citations: list, tool: str) -> None:
    get_client().upsert(CACHE_COLLECTION, points=[PointStruct(
        id=cache_id(question, after),
        vector=vector if vector is not None else embed_question_dense(question),
        payload={
            "question": question,
            "after_key": after_key(after),
            "answer": answer,
            "citations": citations,
            "tool": tool,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )])
