# Phase 5 Setup Guide

1. Configure the existing SQL Server settings and keep `PROOFCHAIN_DB_NAME` pointed at the intended environment.
2. Do not run the Phase 5 SQL draft until ownership mapping, backup, review, and explicit approval are complete.
3. Set `GROQ_API_KEY` only in a secret-managed runtime. Set `GROQ_MODEL`, `EMBEDDING_MODEL`, `VECTOR_STORE_TYPE`, chunk limits, OCR, and timeout variables from `.env.example`.
4. Install optional packages in a controlled environment when enabling providers: `python-docx` for DOCX, `sentence-transformers` plus a compatible local runtime for embeddings, and `groq` for hosted inference. Unit tests do not require live providers.
5. Ensure Tesseract is installed and on PATH before enabling image/scanned-PDF OCR.
6. Run focused tests with `venv\Scripts\pytest.exe backend/tests/test_phase5_services.py -q`; run existing tests only with a writable pytest temp directory and never against the main database.

Missing provider, OCR, or SQL Server connectivity must produce a documented unavailable/pending status rather than fabricated results.
