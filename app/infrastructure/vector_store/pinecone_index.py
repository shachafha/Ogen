from typing import Any


class PineconeIndexAdapter:
    def __init__(self, *, api_key: str, index_name: str):
        from pinecone import Pinecone

        self.index_name = index_name
        self._index = Pinecone(api_key=api_key).Index(index_name)

    def upsert(self, *, vectors: list[dict[str, Any]]) -> None:
        self._index.upsert(vectors=vectors)

    def delete_node_vectors(self, *, floor_id: str, node_id: str) -> int | None:
        self._index.delete(filter={"floor_id": floor_id, "node_id": node_id})
        return None
