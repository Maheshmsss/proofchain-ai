"""Tenant-isolated local vector store (FAISS when installed, numpy fallback)."""

import json
import logging
from pathlib import Path
import threading
from typing import Any

import numpy as np

from backend.app.core.config import get_embedding_dimension, get_vector_store_path, get_vector_store_type

logger = logging.getLogger(__name__)
_STORE_LOCK = threading.Lock()


def _org_store_dir(organization_id: int, base_path: Path | None = None) -> Path:
    root = (base_path or get_vector_store_path()).resolve()
    org_dir = root / f"org_{organization_id}"
    org_dir.mkdir(parents=True, exist_ok=True)
    return org_dir


def _load_org_records(org_dir: Path) -> tuple[list[dict[str, Any]], np.ndarray]:
    meta_file = org_dir / "metadata.json"
    vec_file = org_dir / "vectors.npy"
    dim = get_embedding_dimension()
    if not meta_file.is_file() or not vec_file.is_file():
        return [], np.zeros((0, dim), dtype=np.float32)
    try:
        metadata = json.loads(meta_file.read_text(encoding="utf-8"))
        vectors = np.load(vec_file, allow_pickle=False)
        if vectors.ndim == 1 and vectors.size == 0:
            vectors = np.zeros((0, dim), dtype=np.float32)
        return metadata, vectors.astype(np.float32)
    except Exception as error:
        logger.warning("Failed to load vector store at %s", org_dir)
        raise RuntimeError("Vector store is corrupted or unreadable") from error


def _save_org_records(org_dir: Path, metadata: list[dict[str, Any]], vectors: np.ndarray) -> None:
    meta_file = org_dir / "metadata.json"
    vec_file = org_dir / "vectors.npy"
    meta_file.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    np.save(vec_file, vectors.astype(np.float32), allow_pickle=False)

    # Optionally maintain a FAISS flat inner-product index when faiss is installed
    store_type = get_vector_store_type()
    if store_type in {"auto", "faiss"}:
        try:
            import faiss

            dim = vectors.shape[1] if vectors.ndim == 2 and vectors.shape[0] > 0 else get_embedding_dimension()
            index = faiss.IndexFlatIP(dim)
            if vectors.shape[0] > 0:
                index.add(np.ascontiguousarray(vectors, dtype=np.float32))
            faiss.write_index(index, str(org_dir / "index.faiss"))
        except ImportError as error:
            if store_type == "faiss":
                raise RuntimeError("VECTOR_STORE_TYPE=faiss requires faiss-cpu to be installed.") from error


def replace_document_vectors(
    *,
    organization_id: int,
    document_id: int,
    items: list[dict[str, Any]],
    vectors: list[list[float]],
    base_path: Path | None = None,
) -> int:
    """Idempotently replace all vectors for a single organization's document."""
    if len(items) != len(vectors):
        raise ValueError("Metadata items and vector count must match")
    expected_dim = get_embedding_dimension()
    for vec in vectors:
        if len(vec) != expected_dim:
            raise ValueError(f"Vector dimension mismatch: expected {expected_dim}, got {len(vec)}")

    with _STORE_LOCK:
        org_dir = _org_store_dir(organization_id, base_path)
        existing_meta, existing_vecs = _load_org_records(org_dir)

        keep_indices = [
            idx
            for idx, entry in enumerate(existing_meta)
            if not (
                entry.get("organization_id") == organization_id
                and entry.get("document_id") == document_id
            )
        ]
        kept_meta = [existing_meta[idx] for idx in keep_indices]
        kept_vecs = (
            existing_vecs[keep_indices]
            if keep_indices and existing_vecs.shape[0] > 0
            else np.zeros((0, expected_dim), dtype=np.float32)
        )

        # Deduplicate incoming items by chunk_hash
        seen_hashes: set[str] = set()
        new_meta: list[dict[str, Any]] = []
        new_vecs_list: list[list[float]] = []
        for item, vec in zip(items, vectors):
            if item.get("organization_id") != organization_id:
                raise ValueError("Cross-tenant vector insertion blocked")
            chunk_hash = item.get("chunk_hash")
            if chunk_hash and chunk_hash in seen_hashes:
                continue
            if chunk_hash:
                seen_hashes.add(chunk_hash)
            new_meta.append(item)
            new_vecs_list.append(vec)

        if new_vecs_list:
            added_arr = np.array(new_vecs_list, dtype=np.float32)
            combined_vecs = (
                np.vstack([kept_vecs, added_arr]) if kept_vecs.shape[0] > 0 else added_arr
            )
        else:
            combined_vecs = kept_vecs

        combined_meta = kept_meta + new_meta
        _save_org_records(org_dir, combined_meta, combined_vecs)
        return len(new_meta)


def delete_document_vectors(
    organization_id: int,
    document_id: int,
    base_path: Path | None = None,
) -> int:
    with _STORE_LOCK:
        org_dir = _org_store_dir(organization_id, base_path)
        existing_meta, existing_vecs = _load_org_records(org_dir)
        if not existing_meta:
            return 0
        expected_dim = get_embedding_dimension()
        keep_indices = [
            idx
            for idx, entry in enumerate(existing_meta)
            if not (
                entry.get("organization_id") == organization_id
                and entry.get("document_id") == document_id
            )
        ]
        removed = len(existing_meta) - len(keep_indices)
        if removed == 0:
            return 0
        kept_meta = [existing_meta[idx] for idx in keep_indices]
        kept_vecs = (
            existing_vecs[keep_indices]
            if keep_indices and existing_vecs.shape[0] > 0
            else np.zeros((0, expected_dim), dtype=np.float32)
        )
        _save_org_records(org_dir, kept_meta, kept_vecs)
        return removed


def search_vectors(
    *,
    organization_id: int,
    query_vector: list[float],
    top_k: int = 5,
    document_id: int | None = None,
    min_score: float = 0.05,
    base_path: Path | None = None,
) -> list[dict[str, Any]]:
    expected_dim = get_embedding_dimension()
    if len(query_vector) != expected_dim:
        raise ValueError(f"Query vector dimension mismatch: expected {expected_dim}, got {len(query_vector)}")

    with _STORE_LOCK:
        org_dir = _org_store_dir(organization_id, base_path)
        metadata, vectors = _load_org_records(org_dir)
        if not metadata or vectors.shape[0] == 0:
            return []

        q = np.array(query_vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))
        if q_norm > 0:
            q = q / q_norm

        # Use FAISS when requested/available
        store_type = get_vector_store_type()
        if store_type in {"auto", "faiss"}:
            faiss_path = org_dir / "index.faiss"
            if faiss_path.is_file():
                try:
                    import faiss

                    index = faiss.read_index(str(faiss_path))
                    k = min(len(metadata), max(top_k * 4, top_k))
                    sims, idxs = index.search(q.reshape(1, -1), k)
                    candidates = []
                    for sim, idx in zip(sims[0], idxs[0]):
                        if idx < 0 or idx >= len(metadata):
                            continue
                        entry = metadata[idx]
                        if entry.get("organization_id") != organization_id:
                            continue
                        if document_id is not None and entry.get("document_id") != document_id:
                            continue
                        if float(sim) < min_score:
                            continue
                        candidates.append({**entry, "similarity_score": round(float(sim), 4)})
                    candidates.sort(key=lambda r: r["similarity_score"], reverse=True)
                    return candidates[:top_k]
                except ImportError as error:
                    if store_type == "faiss":
                        raise RuntimeError("VECTOR_STORE_TYPE=faiss requires faiss-cpu to be installed.") from error
            elif store_type == "faiss":
                try:
                    import faiss  # noqa: F401
                except ImportError as error:
                    raise RuntimeError("VECTOR_STORE_TYPE=faiss requires faiss-cpu to be installed.") from error

        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        normed = vectors / norms
        scores_array = normed @ q

        results: list[dict[str, Any]] = []
        for idx, entry in enumerate(metadata):
            if entry.get("organization_id") != organization_id:
                continue
            if document_id is not None and entry.get("document_id") != document_id:
                continue
            score = float(scores_array[idx])
            if score < min_score:
                continue
            results.append({**entry, "similarity_score": round(score, 4)})

        results.sort(key=lambda r: r["similarity_score"], reverse=True)
        return results[:top_k]
