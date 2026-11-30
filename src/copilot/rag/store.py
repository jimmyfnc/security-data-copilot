"""Vector store: a thin, explicit wrapper around a persistent Chroma collection.

We compute embeddings ourselves and hand Chroma the vectors, so the embedding
model is always the one chosen in settings (and never a hidden default).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import chromadb

from copilot.embeddings import Embedder
from copilot.ingest.nist import Chunk

COLLECTION = "nist_800_53"


@dataclass(frozen=True)
class Hit:
    control_id: str
    title: str
    family: str
    part: str
    text: str
    score: float  # cosine similarity, higher is better


class ControlStore:
    def __init__(self, path: Path, embedder: Embedder) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(path))
        self._embedder = embedder

    def _collection(self):
        return self._client.get_or_create_collection(
            COLLECTION,
            metadata={"hnsw:space": "cosine", "embedder": self._embedder.name},
        )

    def rebuild(self, chunks: list[Chunk], batch_size: int = 128) -> int:
        """Drop and re-create the collection from scratch (idempotent ingest)."""
        if any(c.name == COLLECTION for c in self._client.list_collections()):
            self._client.delete_collection(COLLECTION)
        collection = self._collection()
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            collection.add(
                ids=[c.chunk_id for c in batch],
                documents=[c.text for c in batch],
                metadatas=[c.metadata for c in batch],
                embeddings=self._embedder.embed([c.text for c in batch]),
            )
        return collection.count()

    def count(self) -> int:
        return self._collection().count()

    def search(self, query: str, k: int = 5, family: str | None = None) -> list[Hit]:
        collection = self._collection()
        built_with = (collection.metadata or {}).get("embedder")
        if collection.count() and built_with != self._embedder.name:
            raise RuntimeError(
                f"Index was built with embedder {built_with!r} but the current one is "
                f"{self._embedder.name!r}. Re-run `copilot ingest nist`."
            )
        result = collection.query(
            query_embeddings=self._embedder.embed([query]),
            n_results=k,
            where={"family": family} if family else None,
        )
        hits: list[Hit] = []
        for text, meta, distance in zip(
            result["documents"][0], result["metadatas"][0], result["distances"][0], strict=True
        ):
            hits.append(
                Hit(
                    control_id=meta["control_id"],
                    title=meta["title"],
                    family=meta["family"],
                    part=meta["part"],
                    text=text,
                    score=1.0 - distance,
                )
            )
        return hits
