import sys, time

from qdrant_client import QdrantClient

from qdrant_client.models import (
    Distance,
    Modifier,
    PointStruct,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)

from load import load_chunks, server_client, CHUNKS_PATH, COLLECTION, VECTOR_SIZE, PAYLOAD_INDEXES
from fastembed import SparseTextEmbedding


BATCH_SIZE = 256
COLLECTION_V2 = COLLECTION + "_v2"
DENSE = "dense"
SPARSE = "bm25"
BM25_MODEL = "Qdrant/bm25"


def fetch_dense_vectors(client: QdrantClient) -> dict:
    vectors, offset = {}, 0
    while True:
        points, offset = client.scroll(
            collection_name=COLLECTION,
            limit=BATCH_SIZE,
            offset=offset,
            with_payload=False,
            with_vectors=True
        )
        for p in points:
            vectors[str(p.id)] = p.vector
        if offset is None:
            break

    print(f"Copied {len(vectors)} dense vectors from '{COLLECTION}'")
    return vectors

def create_v2(client: QdrantClient) -> None:
    if client.collection_exists(COLLECTION_V2):
        sys.exit(f"'{COLLECTION_V2}' already exists. Delete it in the dashboard to rebuild.")
    client.create_collection(
        collection_name=COLLECTION_V2,
        vectors_config={DENSE: VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE)},
        sparse_vectors_config={SPARSE: SparseVectorParams(modifier=Modifier.IDF)},
    )

    for field, schema in PAYLOAD_INDEXES.items():
        client.create_payload_index(COLLECTION_V2, field, schema)
    print(f"Created '{COLLECTION_V2}' with '{DENSE}' + '{SPARSE}' and {len(PAYLOAD_INDEXES)} payload indexes")


def to_point(chunk: dict, dense_vector: list[float], sparse_vector) -> PointStruct:
    point_id = chunk["chunk_id"]
    payload = {
        k: v for k, v in chunk.items() if k not in ["chunk_id", "embed_text"]
    }
    return PointStruct(
        id=point_id,
        vector={DENSE: dense_vector, SPARSE: SparseVector(indices=sparse_vector.indices.tolist(), values=sparse_vector.values.tolist())},
        payload=payload
    )
    

def main():
    client = server_client()
    create_v2(client)

    chunks = load_chunks(CHUNKS_PATH)

    dense_by_id = fetch_dense_vectors(client)

    missing = [c["chunk_id"] for c in chunks if c["chunk_id"] not in dense_by_id]
    if missing:
        sys.exit(f"{len(missing)} chunks have no dense vector in '{COLLECTION}'")

    bm25 = SparseTextEmbedding(model_name=BM25_MODEL)

    start = time.perf_counter()

    for i in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[i:i+BATCH_SIZE]
        sparse_vectors = list(bm25.embed([c["embed_text"] for c in batch]))
        points = [to_point(c, dense_by_id[c["chunk_id"]], s) for c, s in zip(batch, sparse_vectors)]
        client.upsert(collection_name=COLLECTION_V2, points=points, wait=True)
        print(f"[{i + len(batch)}/{len(chunks)}] {time.perf_counter() - start:.1f}s")
    stored = client.count(COLLECTION_V2, exact=True).count
    print(f"Done in {time.perf_counter() - start:.1f}s. '{COLLECTION_V2}' holds {stored} points.")

if __name__ == "__main__":
    main()