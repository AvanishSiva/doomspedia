from functools import lru_cache

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PayloadSchemaType, PointStruct
import os, sys, json, time, httpx
from pathlib import Path

COLLECTION = "doomspedia"
VECTOR_SIZE = 768 
DISTANCE = Distance.COSINE
PAYLOAD_INDEXES = {
    "release_order": PayloadSchemaType.INTEGER,
    "page_type": PayloadSchemaType.KEYWORD,
    "page_title": PayloadSchemaType.KEYWORD,
    "alt_universe": PayloadSchemaType.BOOL,
}

CHUNKS_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "chunks.jsonl"
BATCH_SIZE = 32
EMBED_MODEL = "nomic-embed-text"
DOC_PREFIX = "search_document: "

@lru_cache(maxsize=1)
def get_client():
    url = os.environ.get("QDRANT_URL")
    if url:
        return QdrantClient(url=url, api_key=os.environ.get("QDRANT_API_KEY"))
    from corpus import load_corpus  # here, not at the top: corpus imports load
    return load_corpus()


def server_client() -> QdrantClient:
    """Ingest always writes to the real server, never to the embedded copy get_client() may return."""
    return QdrantClient(os.environ.get("QDRANT_URL", "http://localhost:6333"))


def ensure_collection(client: QdrantClient):
    if not client.collection_exists(COLLECTION):
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=DISTANCE),
        )
        print(f"Created '{COLLECTION}' ({VECTOR_SIZE} dims, {DISTANCE.value})")
        return

    params = client.get_collection(COLLECTION).config.params.vectors
    if params.size != VECTOR_SIZE or params.distance != DISTANCE:
        sys.exit(
            f"'{COLLECTION}' exists with size={params.size}, distance={params.distance.value}, "
            f"but this code expects size={VECTOR_SIZE}, distance={DISTANCE.value}. "
            f"Delete the collection or use a new name."
        )
    print(f"'{COLLECTION}' already exists with matching config")


def ensure_payload_indexes(client: QdrantClient) -> None:
    existing = client.get_collection(COLLECTION).payload_schema
    for field, schema in PAYLOAD_INDEXES.items():
        if field in existing:
            print(f"Index on '{field}' already exists")
        else:
            client.create_payload_index(COLLECTION, field, schema)
            print(f"Created index on '{field}' ({schema.value})")

def load_chunks(path: Path):
    chunks =[]
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            chunks.append(json.loads(line))

    return chunks

def with_prefix(text: str) -> str:
    return DOC_PREFIX + text

def to_point(chunk: dict, vector: list[float]) -> dict:
    point_id = chunk["chunk_id"]
    payload = {
        k :v for k, v in chunk.items() if k not in ["chunk_id", "embed_text"]
    }
    return PointStruct(id=point_id, vector=vector, payload=payload)



def embed_batch(ollama: httpx.Client, batch: list) -> list:
    response = ollama.post("/api/embed", json={"model": EMBED_MODEL, "input": batch})
    response.raise_for_status()
    embeddings = response.json()["embeddings"]
    if len(embeddings) != len(batch):
        sys.exit(f"Asked for {len(batch)} embeddings, got {len(embeddings)}")
    bad = [len(v) for v in embeddings if len(v) != VECTOR_SIZE]
    if bad:
        sys.exit(f"Found {len(bad)} embeddings with wrong size: {bad}")

    return embeddings

def embed_and_upsert(client: QdrantClient) -> None:
    chunks = load_chunks(CHUNKS_PATH)
    total = len(chunks)
    print(f"Loaded {total} chunks from '{CHUNKS_PATH}'")

    ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    start = time.perf_counter()

    with httpx.Client(base_url = ollama_url, timeout=300) as ollama:
        for i in range(0, total, BATCH_SIZE):
            batch = chunks[i:i+BATCH_SIZE]
            vectors = embed_batch(ollama, [with_prefix(c["embed_text"]) for c in batch])
            points = [to_point(c,v) for c,v in zip(batch, vectors)]
            client.upsert(COLLECTION, points)

            done = i + len(batch)
            elapsed = time.perf_counter() - start
            print(f"[{done}/{total}] {elapsed:.1f}s ({done / elapsed:.1f} chunks/s)")
        elapsed = time.perf_counter() - start
    stored = client.count(COLLECTION, exact=True).count
    print(f"Done: {total} chunks in {elapsed:.1f}s. Collection now holds {stored} points.")
    if stored != total:
        print(f"Warning: expected {total} points, found {stored}. Duplicate chunk_ids?")



if __name__ == "__main__":
    client = server_client()
    ensure_collection(client)
    ensure_payload_indexes(client)
    embed_and_upsert(client)