"""Per-project ChromaDB collections with local hashed embeddings (no embedding API needed)."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import chromadb
from chromadb.errors import NotFoundError


class RagConfigurationError(RuntimeError):
    """Raised when semantic retrieval cannot be completed."""


def embed(text: str, dimensions: int = 384) -> list[float]:
    """Hash each word into a bucket, then L2-normalise. Stable and offline.

    ponytail: bag-of-words hashing; swap for a real embedding model if retrieval quality matters more than zero setup.
    """
    vector = [0.0] * dimensions
    for token in re.findall(r"[a-z0-9]{2,}", text.lower()):
        vector[int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big") % dimensions] += 1.0
    magnitude = sum(value * value for value in vector) ** 0.5
    return [value / magnitude for value in vector] if magnitude else vector


class VectorStore:
    def __init__(self) -> None:
        root = Path(os.getenv("APP_DATA_DIR", "data")) / "chroma"
        root.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(root))

    @staticmethod
    def _name(project_id: str) -> str:
        return f"fincycle_{project_id}"

    def index(self, project_id: str, documents: list[dict]) -> int:
        ids, texts, metadata = [], [], []
        for document in documents:
            for chunk in document.get("chunks", []):
                ids.append(f"{document['id']}:{chunk['id']}")
                texts.append(chunk["text"])
                metadata.append({
                    "document_id": document["id"], "document_name": document["name"], "chunk_id": chunk["id"],
                    "source_url": document.get("source_url", ""), "source_version": document.get("version", ""),
                    "effective_date": document.get("effective_date", ""),
                })
        if not texts:
            raise RagConfigurationError("No text chunks were available for indexing.")
        collection = self.client.get_or_create_collection(self._name(project_id), metadata={"hnsw:space": "cosine"})
        collection.upsert(ids=ids, documents=texts, metadatas=metadata, embeddings=[embed(text) for text in texts])
        return len(texts)

    def retrieve(self, project_id: str, query: str, limit: int = 8) -> list[dict]:
        try:
            collection = self.client.get_collection(self._name(project_id))
        except (NotFoundError, ValueError) as exc:
            raise RagConfigurationError("The project's vector collection is missing. Recreate the project.") from exc
        result = collection.query(query_embeddings=[embed(query)], n_results=min(limit, collection.count()), include=["documents", "metadatas", "distances"])
        return [
            {
                "id": meta["chunk_id"], "text": text, "document_id": meta["document_id"], "document_name": meta["document_name"],
                "relevance": round(max(0.0, 1 - distance / 2), 2), "source_url": meta.get("source_url") or None,
                "source_version": meta.get("source_version") or None, "effective_date": meta.get("effective_date") or None,
            }
            for text, meta, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0], strict=True)
        ]

    def delete(self, project_id: str) -> None:
        try:
            self.client.delete_collection(self._name(project_id))
        except (NotFoundError, ValueError):
            pass
