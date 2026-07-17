"""ChromaDB wrapper for paper embeddings and user interest vectors."""

from __future__ import annotations

from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

PAPER_COLLECTION = "paper_embeddings"
USER_COLLECTION = "user_interest"
EMBEDDING_DIM = 128


class VectorStore:
    """ChromaDB wrapper for paper embeddings and user interest vectors."""

    def __init__(self, persist_path: str = "./data/chroma"):
        Path(persist_path).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=persist_path,
            settings=ChromaSettings(anonymized_telemetry=False),
        )

    def get_or_create_paper_collection(self):
        """Get or create the paper_embeddings collection (128-dim)."""
        return self._client.get_or_create_collection(
            name=PAPER_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )

    def get_or_create_user_collection(self):
        """Get or create the user_interest collection."""
        return self._client.get_or_create_collection(
            name=USER_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )

    def add_paper_embedding(self, arxiv_id: str, embedding: list[float],
                            metadata: dict | None = None) -> None:
        """Add a paper embedding. Uses arxiv_id as the document id (upsert)."""
        collection = self.get_or_create_paper_collection()
        kwargs = {"ids": [arxiv_id], "embeddings": [embedding]}
        if metadata:
            kwargs["metadatas"] = [metadata]
        collection.upsert(**kwargs)

    def search_similar_papers(self, query_embedding: list[float], n_results: int = 20,
                              where: dict | None = None) -> list[dict]:
        """Search for papers by embedding similarity.

        Returns list of ``{id, distance, metadata}``.
        """
        collection = self.get_or_create_paper_collection()
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where,
        )
        items: list[dict] = []
        if results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                item: dict = {"id": doc_id}
                if results["distances"] and results["distances"][0]:
                    item["distance"] = results["distances"][0][i]
                if results["metadatas"] and results["metadatas"][0]:
                    item["metadata"] = results["metadatas"][0][i]
                items.append(item)
        return items

    def add_user_interest(self, embedding: list[float]) -> None:
        """Update the user interest vector (single document with id='user')."""
        collection = self.get_or_create_user_collection()
        collection.upsert(
            ids=["user"],
            embeddings=[embedding],
        )
