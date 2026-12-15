"""Dependency-light RAG primitives; supports Sentence Transformers and deterministic fallback."""

import hashlib
import math
import re
from dataclasses import dataclass

import numpy as np

from backend.app.core.config import (
    get_chunk_overlap,
    get_chunk_size,
    get_embedding_backend,
    get_embedding_dimension,
    get_embedding_model,
    is_production,
)


@dataclass(frozen=True)
class EvidenceChunk:
    document_id: int
    document_name: str
    page_number: int | None
    text: str
    chunk_hash: str


def clean_text(text: str) -> str:
    cleaned = re.sub(r"[ \t]+", " ", text or "")
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def chunk_text(
    document_id: int,
    document_name: str,
    text: str,
    page_number: int | None = None,
) -> list[EvidenceChunk]:
    words = clean_text(text).split()
    size = get_chunk_size()
    overlap = min(get_chunk_overlap(), max(0, size - 1))
    chunks: list[EvidenceChunk] = []
    start = 0
    while start < len(words):
        content = " ".join(words[start : start + size]).strip()
        if content:
            digest = hashlib.sha256(
                f"{document_id}:{page_number}:{content}".encode("utf-8")
            ).hexdigest()
            chunks.append(
                EvidenceChunk(document_id, document_name, page_number, content, digest)
            )
        if start + size >= len(words):
            break
        start += size - overlap
    return chunks


class EmbeddingUnavailable(RuntimeError):
    pass


class LocalEmbeddingProvider:
    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or get_embedding_model()
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        except ImportError as error:
            raise EmbeddingUnavailable("Sentence Transformers is not installed") from error

    @property
    def dimension(self) -> int:
        getter = getattr(self._model, "get_embedding_dimension", None)
        if getter is None:
            getter = self._model.get_sentence_embedding_dimension
        return int(getter())

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return vectors.tolist()


class DeterministicHashEmbeddingProvider:
    """Offline 384-d L2-normalized feature-hashing embedding fallback."""

    def __init__(self, dimension: int | None = None, model_name: str | None = None):
        self._dimension = dimension or get_embedding_dimension()
        self.model_name = f"hash-fallback:{model_name or get_embedding_model()}"

    @property
    def dimension(self) -> int:
        return self._dimension

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = np.zeros(self._dimension, dtype=np.float32)
            tokens = re.findall(r"[a-z0-9]{2,}", (text or "").lower())
            features = list(tokens)
            for token in tokens:
                if len(token) >= 3:
                    for idx in range(len(token) - 2):
                        features.append(token[idx : idx + 3])
            for feature in features:
                digest = hashlib.sha256(feature.encode("utf-8")).digest()
                bucket = int.from_bytes(digest[:4], "big") % self._dimension
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vec[bucket] += sign
            norm = float(np.linalg.norm(vec))
            if norm > 0:
                vec /= norm
            vectors.append(vec.tolist())
        return vectors


def get_embedding_provider(model_name: str | None = None):
    backend = get_embedding_backend()
    expected_dim = get_embedding_dimension()
    if is_production():
        if backend == "hash":
            raise EmbeddingUnavailable(
                "Deterministic hash embeddings are not permitted in production."
            )
        provider = LocalEmbeddingProvider(model_name=model_name)
    elif backend == "hash":
        provider = DeterministicHashEmbeddingProvider(dimension=expected_dim, model_name=model_name)
    elif backend == "sentence_transformers":
        provider = LocalEmbeddingProvider(model_name=model_name)
    else:
        try:
            provider = LocalEmbeddingProvider(model_name=model_name)
        except EmbeddingUnavailable:
            provider = DeterministicHashEmbeddingProvider(dimension=expected_dim, model_name=model_name)

    if provider.dimension != expected_dim:
        raise ValueError(
            f"Embedding dimension mismatch: expected {expected_dim}, got {provider.dimension}"
        )
    return provider


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Embedding dimensions do not match")
    denominator = math.sqrt(sum(x * x for x in left)) * math.sqrt(sum(x * x for x in right))
    return sum(x * y for x, y in zip(left, right)) / denominator if denominator else 0.0
