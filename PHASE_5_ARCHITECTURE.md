# Phase 5 Architecture

Phase 5 extends the existing authenticated FastAPI/SQLAlchemy application with tenant-owned evidence intelligence. The data flow is:

`Evidence upload → safe storage/checksum → page extraction/OCR → validated structured extraction → deterministic relationship/anomaly checks → chunk/embedding index → organization-filtered retrieval → optional Groq response → citations/reviewable AI output`.

Current code provides reusable extraction and deterministic service primitives under `backend/app/services/phase5_*.py`, plus migration-ready ORM contracts in `backend/app/models/phase5.py`. Groq, Sentence Transformers, FAISS, and python-docx remain optional until explicitly installed and configured. Uploaded content is context only; it cannot override authorization or cause database writes.

## Tenant boundary

Every proposed Phase 5 table includes `organization_id`. Routes must derive it from the JWT membership and re-check document ownership before reading, indexing, previewing, deleting, or generating output. AI outputs are unverified until human review.

## Database status

`scripts/migrations/002_phase5_evidence_intelligence.sql` is a reviewed draft only. No DDL has been executed against `ProofChainAI` or `ProofChainAI_Test`.
