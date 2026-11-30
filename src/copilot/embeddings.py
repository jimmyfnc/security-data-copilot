"""Swappable embedding backends.

Every backend exposes the same tiny interface: ``embed(list[str]) -> list[list[float]]``.
Keeping this explicit (instead of hiding it inside a framework) is the point of
step 1: you can see exactly what goes into the vector store.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

import httpx

from copilot.config import Settings


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    """Local model via sentence-transformers. Uses the GPU automatically if present."""

    def __init__(self, model: str) -> None:
        from sentence_transformers import SentenceTransformer  # lazy: heavy import

        self.name = f"st:{model}"
        self._model = SentenceTransformer(model)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return vectors.tolist()


class OllamaEmbedder:
    """Embeddings from a local Ollama server (e.g. ``nomic-embed-text``)."""

    def __init__(self, model: str, host: str) -> None:
        self.name = f"ollama:{model}"
        self._model = model
        self._url = f"{host.rstrip('/')}/api/embed"

    def embed(self, texts: list[str]) -> list[list[float]]:
        resp = httpx.post(self._url, json={"model": self._model, "input": texts}, timeout=120)
        resp.raise_for_status()
        return resp.json()["embeddings"]


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder.

    No model download and no network, so tests and CI can exercise the whole
    pipeline. It only matches on shared words, so it is NOT a substitute for a
    real embedding model. Comparing its eval score to a real model's is a
    nice way to see what semantic embeddings actually buy you.
    """

    name = "hash"

    def __init__(self, dim: int = 1024) -> None:
        self._dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            if len(token) < 3:
                continue
            bucket = int.from_bytes(hashlib.md5(token.encode()).digest()[:4], "big") % self._dim
            vec[bucket] += 1.0
        # Dampen term frequency, then L2-normalise so cosine distance behaves.
        vec = [math.log1p(v) for v in vec]
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


def get_embedder(settings: Settings) -> Embedder:
    provider = settings.embed_provider.lower()
    if provider == "hash":
        return HashEmbedder()
    if provider == "ollama":
        return OllamaEmbedder(settings.embed_model, settings.ollama_host)
    if provider in {"sentence-transformers", "st"}:
        return SentenceTransformerEmbedder(settings.embed_model)
    raise ValueError(f"Unknown EMBED_PROVIDER: {settings.embed_provider!r}")
