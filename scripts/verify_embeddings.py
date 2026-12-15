"""Container-side check for torch, sentence-transformers, FAISS and the model cache.

Runs with no network access expected: the image bakes
sentence-transformers/all-MiniLM-L6-v2 and sets HF_HUB_OFFLINE=1.  Any silent
fallback to the deterministic hash provider is treated as a failure so the
staging report can only claim a real embedding run.

Usage (script is piped into the running container, not copied into the image):

    Get-Content scripts/verify_embeddings.py |
        docker compose --env-file .env.staging --env-file .env.staging.phase2 -f docker-compose.staging.yml exec -T backend python -
"""

from __future__ import annotations

import json
import os

import faiss
import numpy as np
import torch

from backend.app.services.phase5_rag import (
    LocalEmbeddingProvider,
    get_embedding_backend,
    get_embedding_dimension,
    get_embedding_model,
    get_embedding_provider,
)

report: dict[str, object] = {}

report["torch_version"] = torch.__version__
report["cuda_available"] = torch.cuda.is_available()
report["embedding_backend_env"] = get_embedding_backend()
report["embedding_model_env"] = get_embedding_model()
report["embedding_dim_env"] = get_embedding_dimension()
report["hf_home"] = os.getenv("HF_HOME")
report["hf_hub_offline"] = os.getenv("HF_HUB_OFFLINE")
report["transformers_offline"] = os.getenv("TRANSFORMERS_OFFLINE")

# 1. The factory must return the real model, never the hash fallback.
provider = get_embedding_provider()
report["provider_class"] = type(provider).__name__
if not isinstance(provider, LocalEmbeddingProvider):
    raise SystemExit(
        f"FAIL: factory returned {type(provider).__name__}, expected LocalEmbeddingProvider"
    )

# 2. A real encode call on the loaded model.
texts = [
    "Invoice INV-2026-001 totals 12500 for Acme Trading.",
    "Purchase order PO-77 was delivered in full to the warehouse.",
    "The delivery challan references an unrelated shipment.",
]
vectors = provider.encode(texts)
array = np.asarray(vectors, dtype=np.float32)
report["encoded_count"] = int(array.shape[0])
report["embedding_dimension"] = int(array.shape[1])
if array.shape[1] != 384:
    raise SystemExit(f"FAIL: expected 384 dimensions, got {array.shape[1]}")
if array.shape[0] != len(texts):
    raise SystemExit(f"FAIL: expected {len(texts)} vectors, got {array.shape[0]}")
if not np.isfinite(array).all():
    raise SystemExit("FAIL: embedding contains non-finite values")
norms = np.linalg.norm(array, axis=1)
report["vector_norms"] = [round(float(n), 6) for n in norms]
if not all(0.9 <= float(n) <= 1.1 for n in norms):
    raise SystemExit(f"FAIL: vectors are not L2-normalised: {report['vector_norms']}")

# 3. FAISS initialisation, insertion and retrieval.
index = faiss.IndexFlatIP(array.shape[1])
index.add(array)
report["faiss_index_size"] = int(index.ntotal)
report["faiss_metric"] = "inner_product"
scores, ids = index.search(array[0:1], k=3)
report["search_ids"] = [int(i) for i in ids[0]]
report["search_scores"] = [round(float(s), 6) for s in scores[0]]
if int(ids[0][0]) != 0:
    raise SystemExit(f"FAIL: nearest neighbour should be the query itself, got {int(ids[0][0])}")
if float(scores[0][0]) < 0.99:
    raise SystemExit(f"FAIL: self-similarity should be ~1.0, got {float(scores[0][0])}")

# 4. Query with new text: the invoice sentence must rank first.
query = provider.encode(["Which invoice total is 12500?"])
q_scores, q_ids = index.search(np.asarray(query, dtype=np.float32), k=3)
report["query_ids"] = [int(i) for i in q_ids[0]]
report["query_scores"] = [round(float(s), 6) for s in q_scores[0]]
if int(q_ids[0][0]) != 0:
    raise SystemExit(
        f"FAIL: semantic query ranked the wrong document first: {report['query_ids']}"
    )

# 5. Model cache must be on disk so restarts do not re-download.
cache_root = os.getenv("HF_HOME", "")
model_dir = os.path.join(
    cache_root, "hub", "models--sentence-transformers--all-MiniLM-L6-v2", "snapshots"
)
report["model_cache_present"] = os.path.isdir(model_dir)
if not report["model_cache_present"]:
    raise SystemExit(f"FAIL: expected cached model under {model_dir}")

report["status"] = "PASS"
print(json.dumps(report, indent=2))
