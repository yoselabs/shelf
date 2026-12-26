from __future__ import annotations

import hashlib
import math

__all__ = ["HashEmbedder", "hash_vector"]


def hash_vector(text: str, dim: int) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [digest[i % len(digest)] - 127.5 for i in range(dim)]
    norm = math.sqrt(sum(x * x for x in raw))
    return [x / norm for x in raw]


class HashEmbedder:
    def __init__(self, dim: int = 384, model_id: str = "hash") -> None:
        self.dim = dim
        self.model_id = model_id

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [hash_vector(text, self.dim) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return hash_vector(text, self.dim)
