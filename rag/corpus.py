"""The corpus as one file, for the deployed app (#9.2).

Qdrant Cloud stopped creating free clusters, and the corpus is small (3,468 points), so the Lambda
loads it into an embedded, in-process Qdrant at cold start (~0.7 s) instead of calling a server.

    python corpus.py export      # local Qdrant server -> data/corpus/doomspedia_v2.jsonl.gz
    python corpus.py check       # load the file and compare counts with the server

Format: gzip JSON lines. Line 1 is a header (collection, vector config, point count); then one
point per line: {"id", "dense": [...], "bm25": {"indices", "values"}, "payload"}.
Run export again after every ingest, or the deployed app serves the old data.
"""
import gzip
import json
import os
import sys
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import (Distance, Modifier, PointStruct, SparseVector, SparseVectorParams,
                                  VectorParams)

from load import VECTOR_SIZE
from load_v2 import COLLECTION_V2, DENSE, SPARSE

CORPUS_FILE = Path(os.environ.get(
    "CORPUS_FILE", Path(__file__).resolve().parent.parent / "data" / "corpus" / f"{COLLECTION_V2}.jsonl.gz"))
FORMAT_VERSION = 1


def server_client() -> QdrantClient:
    return QdrantClient(os.environ.get("QDRANT_URL", "http://localhost:6333"))


def export(path: Path = CORPUS_FILE) -> int:
    client = server_client()
    expected = client.get_collection(COLLECTION_V2).points_count
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    count, offset = 0, None
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        f.write(json.dumps({"format": FORMAT_VERSION, "collection": COLLECTION_V2, "dense_size": VECTOR_SIZE,
                            "points": expected}) + "\n")
        while True:
            batch, offset = client.scroll(COLLECTION_V2, limit=512, offset=offset,
                                          with_payload=True, with_vectors=True)
            for p in batch:
                sparse = p.vector[SPARSE]
                f.write(json.dumps({
                    "id": p.id,
                    "dense": p.vector[DENSE],
                    SPARSE: {"indices": sparse.indices, "values": sparse.values},
                    "payload": p.payload,
                }, ensure_ascii=False) + "\n")
                count += 1
            if offset is None:
                break
    if count != expected:
        tmp.unlink()
        raise RuntimeError(f"exported {count} points but the collection has {expected}")
    tmp.replace(path)
    return count


def load_corpus(path: Path = CORPUS_FILE) -> QdrantClient:
    """An in-memory Qdrant holding the corpus, with the same collection name and vectors as the server."""
    client = QdrantClient(":memory:")
    with gzip.open(path, "rt", encoding="utf-8") as f:
        header = json.loads(next(f))
        if header.get("format") != FORMAT_VERSION or header["dense_size"] != VECTOR_SIZE:
            raise ValueError(f"{path} has format {header.get('format')} / size {header.get('dense_size')}, "
                             f"expected {FORMAT_VERSION} / {VECTOR_SIZE}")
        client.create_collection(
            header["collection"],
            vectors_config={DENSE: VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE)},
            sparse_vectors_config={SPARSE: SparseVectorParams(modifier=Modifier.IDF)},
        )
        batch = []
        for line in f:
            row = json.loads(line)
            batch.append(PointStruct(id=row["id"], payload=row["payload"], vector={
                DENSE: row["dense"], SPARSE: SparseVector(**row[SPARSE])}))
            if len(batch) == 500:
                client.upsert(header["collection"], batch)
                batch = []
        if batch:
            client.upsert(header["collection"], batch)
    loaded = client.count(header["collection"]).count
    if loaded != header["points"]:
        raise ValueError(f"{path} says {header['points']} points but {loaded} loaded")
    return client


def check(path: Path = CORPUS_FILE) -> None:
    import time
    start = time.perf_counter()
    local = load_corpus(path)
    took = time.perf_counter() - start
    local_n = local.count(COLLECTION_V2).count
    server_n = server_client().count(COLLECTION_V2).count
    print(f"{path.name}: {path.stat().st_size / 1e6:.1f} MB, {local_n} points, loaded in {took:.1f}s; "
          f"server has {server_n}: {'OK' if local_n == server_n else 'MISMATCH'}")
    if local_n != server_n:
        sys.exit(1)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "export":
        print(f"exported {export()} points to {CORPUS_FILE}")
    elif command == "check":
        check()
    else:
        sys.exit(__doc__)
