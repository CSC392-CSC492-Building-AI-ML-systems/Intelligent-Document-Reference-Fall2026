"""Text embedders for the vector half of search.

FastEmbedder runs a small model on the CPU through ONNX (no torch); the model
downloads once, then everything runs offline. HashEmbedder needs no model at
all: tests use it so they stay fast and offline.
"""
import hashlib
import math
import os
import re
from pathlib import Path
from typing import Protocol


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    """Bag of words hashed into a fixed-size unit vector. Lexical only, but deterministic."""

    def __init__(self, dim: int = 64):
        self.name, self.dim = f"hash-{dim}", dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in re.findall(r"\w+", text.lower()):
            h = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest(), "little")
            vec[h % self.dim] += 1.0 if h >> 63 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


# fastembed's own default is the system temp folder, which gets cleaned, and then "offline" needs the network again.
MODEL_CACHE = Path(os.environ.get("AUTODOCS_MODEL_CACHE", Path.home() / ".cache" / "autodocs" / "models"))

# Short names for the models we compare (both 384 dimensions, both run on CPU through ONNX).
MODELS = {
    "bge-small": "BAAI/bge-small-en-v1.5",                            # MIT
    "granite-small": "ibm-granite/granite-embedding-small-english-r2",  # Apache-2.0, permissively licensed training data
}


class FastEmbedder:
    """A fastembed model, bge-small-en-v1.5 by default. query_embed adds the model's query prefix if it has one."""

    def __init__(self, model: str = "bge-small"):
        from fastembed import TextEmbedding

        name = MODELS.get(model, model)
        dims = {m["model"]: m["dim"] for m in TextEmbedding.list_supported_models()}
        self.name, self.dim = name, dims[name]
        self._model = TextEmbedding(model_name=name, cache_dir=str(MODEL_CACHE))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts, batch_size=64)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()
