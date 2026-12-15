# ProofChain AI — Phase 5 Known Limitations

1. **Optional AI/Document Dependencies in Local Venv:** `groq`, `sentence-transformers`, `faiss-cpu`, `python-docx`, `ragas`, and `deepeval` are not installed in the current Python 3.14 `venv`. Adapters are implemented for all of them, with safe fallbacks:
   - Groq calls use a direct HTTPS client (`urllib.request`) when `GROQ_API_KEY` is configured and return controlled grounded/extractive output or `503` when unavailable.
   - DOCX uses `zipfile` + `xml.etree.ElementTree` fallback when `python-docx` is absent.
   - Embeddings use a deterministic 384-d feature-hashing `numpy` fallback when `PROOFCHAIN_EMBEDDING_BACKEND=auto` and `sentence-transformers` is absent (set `PROOFCHAIN_EMBEDDING_BACKEND=sentence_transformers` to fail closed if the model is required).
   - Vector search uses persistent per-tenant `numpy` cosine storage (`vectors.npy` + `metadata.json`) and maintains `index.faiss` when `faiss` is installed.
2. **Database Migrations Not Executed:** [001_multi_tenant_ownership_and_uniqueness.sql](./scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql) and [002_phase5_evidence_intelligence.sql](./scripts/migrations/002_phase5_evidence_intelligence.sql) have not been executed against `ProofChainAI` or `ProofChainAI_Test` pending explicit operator approval.
3. **Background Extraction Scope:** FastAPI `BackgroundTasks` runs in-process; high-volume production OCR should move to an external worker queue (e.g., Celery/RQ + Redis) with retry dead-letter handling.
4. **Malware Scanning:** `PROOFCHAIN_MALWARE_SCANNER=clamav` requires an external ClamAV `clamd` daemon; it defaults to `disabled` in development.
5. **Evaluation Dataset:** [dataset.json](./backend/app/evaluation/dataset.json) is a small synthetic baseline (`4` extraction cases, `2` OCR cases, `3` RAG queries, `3` anomaly cases) and must be expanded with domain-approved fixtures before production sign-off.
