"""Embedding backends.

* ``HashingEmbedder`` (default): deterministic feature hashing of word uni/bigrams.
  Lexical, not semantic — but dependency-free, offline, reproducible in tests.
* ``FastEmbedEmbedder``: local ONNX sentence embeddings (e.g. BGE). Install the
  ``memory`` extra and set ``EMBEDDING_BACKEND=fastembed``; the model downloads
  on first use.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import re
from typing import Protocol

import numpy as np

_WORD = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    dim: int
    name: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    name = "hashing-v1"

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        words = _WORD.findall(text.lower())
        feats = words + [f"{a}_{b}" for a, b in itertools.pairwise(words)]
        v = np.zeros(self.dim, dtype=np.float32)
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = float(np.linalg.norm(v))
        return (v / n).tolist() if n else v.tolist()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class FastEmbedEmbedder:  # pragma: no cover - optional dependency
    def __init__(self, model: str) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model)
        self.name = f"fastembed:{model}"
        self.dim = len(next(iter(self._model.embed(["probe"]))))

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await asyncio.to_thread(lambda: [v.tolist() for v in self._model.embed(texts)])


def build_embedder(backend: str, model: str) -> Embedder:
    if backend == "fastembed":
        return FastEmbedEmbedder(model)
    return HashingEmbedder()
