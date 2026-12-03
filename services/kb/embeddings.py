"""Text embeddings for M6.

- ``SentenceTransformerEmbedder``: ``sentence-transformers/all-MiniLM-L6-v2``
  (384 dimensions, CPU, normalised), the model chosen for the knowledge base.
- ``HashingEmbedder``: a deterministic bag-of-words embedder with no model, so
  unit tests run fast and offline. It is never used in a deployment.
"""

from __future__ import annotations

import hashlib
import math
import re
from itertools import pairwise
from typing import Any, Protocol

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

_TOKEN = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    @property
    def name(self) -> str: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL, batch_size: int = 64) -> None:
        from sentence_transformers import SentenceTransformer  # heavy: imported on first use

        self._model: Any = SentenceTransformer(model_name, device="cpu")
        self._name = model_name
        self._batch_size = batch_size

    @property
    def name(self) -> str:
        return self._name

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in vectors]


class HashingEmbedder:
    """Feature hashing of word unigrams and bigrams, L2-normalised. Tests only."""

    def __init__(self, dimensions: int = 256) -> None:
        self._dimensions = dimensions

    @property
    def name(self) -> str:
        return f"hashing-{self._dimensions}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(text) for text in texts]

    def _one(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        tokens = _TOKEN.findall(text.lower())
        for feature in tokens + [f"{a}_{b}" for a, b in pairwise(tokens)]:
            digest = hashlib.md5(feature.encode(), usedforsecurity=False).digest()
            index = int.from_bytes(digest[:4], "big") % self._dimensions
            vector[index] += 1.0 if digest[4] % 2 else -1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]
