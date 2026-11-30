from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PayloadSchemaType
import os, sys

COLLECTION = "doomspedia"
VECTOR_SIZE = 768 
DISTANCE = Distance.COSINE
PAYLOAD_INDEXES = {
    "release_order": PayloadSchemaType.INTEGER,
    "page_type": PayloadSchemaType.KEYWORD,
    "page_title": PayloadSchemaType.KEYWORD,
}

def get_client():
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



if __name__ == "__main__":
    client = get_client()
    ensure_collection(client)
    ensure_payload_indexes(client)