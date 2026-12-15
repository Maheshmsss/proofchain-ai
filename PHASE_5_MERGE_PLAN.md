# Phase 5 Merge Plan

## Scope and safety status

- Primary project inspected: `D:\proofchain-ai`.
- Phase 5 archive inspected from `C:\Users\USER\Downloads\proofchain-ai-phase5-implementation.zip`.
- Archive was extracted only to a separate inspection directory under Downloads; it was not extracted over the primary project.
- External backup created before inspection: `C:\Users\USER\Downloads\proofchain-ai-backup-20261211-1930` (7,900 files).
- `ProofChainAI` and `ProofChainAI_Test` were not contacted or modified.
- No project source files have been changed as part of this inspection and planning phase.

## Executive comparison

The primary project is the source of truth and already contains substantial Phase 4.1 hardening and a partial/native Phase 5 implementation:

- Existing authentication includes JWT access/refresh handling, Redis-backed revocation, refresh reuse protections, rate limiting, organization switching, and tenant-scoped queries.
- Existing document upload, tenant-specific storage, file-signature/decompression checks, malware-scanner hook, preview/download, extraction, audit logging, and document relationships must be preserved.
- Existing Phase 5 modules already cover persistence models, extraction primitives, validated structured extraction, chunking/embedding primitives, deterministic anomaly helpers, and offline metric helpers.
- The archive adds a separate AI orchestration stack (`backend.app.ai`), a local SQLite vector-store adapter, an `/ai` router, AI frontend page, optional dependency manifest, synthetic evaluation data, and tests.
- The archive also contains older/conflicting versions of primary files. These are not candidates for blind copying.

## New files to add after approval

These archive files are candidates for selective integration, subject to import/config/security review:

### Backend AI adapters and orchestration

- `backend/app/ai/__init__.py`
- `backend/app/ai/config.py` — adapt to the primary configuration getters and preserve existing environment names.
- `backend/app/ai/embeddings.py` — lazy Sentence Transformers adapter.
- `backend/app/ai/groq_client.py` — lazy Groq adapter with configurable model and timeout.
- `backend/app/ai/structured_extraction.py` — only where it complements, rather than duplicates, the primary validated schemas.
- `backend/app/ai/evidence_pipeline.py` — adapt to primary extraction/status/audit behavior.
- `backend/app/ai/anomaly_detection.py` — merge with existing deterministic anomaly helpers.
- `backend/app/rag/__init__.py`
- `backend/app/rag/vector_store.py` — local sidecar adapter, mandatory organization filtering, and safe path handling.
- `backend/app/evaluation/metrics.py` — metric helpers if they add coverage beyond the existing service helpers.

### Tests and evaluation assets

- `backend/tests/test_phase5_ai.py`, selectively merged or reconciled with existing `test_phase5_services.py`.
- `evaluation_data/phase5_golden_sample.jsonl`.
- `scripts/evaluate_phase5.py`.

### Frontend

- `frontend/js/pages/ai-evidence.js` — adapt to the primary authenticated API service and current UI conventions.

### Documentation/configuration

- Optional dependency manifest, preferably merged as `requirements-ai.txt`.
- Relevant setup/API documentation sections, rewritten for the merged architecture.

## Existing files to modify

Only the following primary files are expected to require changes, after approval:

- `backend/main.py` — register the merged AI router only; preserve all existing middleware and routers.
- `backend/app/core/config.py` — add narrowly scoped AI/vector configuration aliases or getters while preserving upload, SQL Server, CORS, Redis, JWT, and rate-limit settings.
- `.env.example` — add placeholders for AI/vector settings only; do not touch `.env`.
- `backend/app/api/routes/documents.py` — only if processing status/retry/checksum metadata needs a compatible extension; preserve upload, preview, download, extraction, tenant filters, and audit transactions.
- `backend/app/services/phase5_*.py` — reconcile duplicate behavior with the archive's AI adapters instead of creating two competing service paths.
- `backend/app/models/phase5.py` / `backend/app/database/base.py` — inspect only; existing Phase 5 models are already registered in the primary and should not be duplicated.
- `frontend/js/app.js` — register the AI evidence page if not already present.
- `frontend/js/services/api.js` — only if a small authenticated helper is needed; preserve in-memory access tokens and refresh-cookie behavior.
- `frontend/css/style.css` or existing page/component files — only for compatible styling, avoiding unrelated redesign.
- `requirements.txt` — likely no required changes because the primary already includes PDF/OCR/XLSX dependencies; optional AI packages belong in `requirements-ai.txt`.

## Conflicting files that must not overwrite primary files

The archive contains conflicting versions of:

- `backend/main.py`
- `backend/app/core/config.py`
- `backend/app/database/base.py`
- `backend/app/auth/security.py`
- `backend/app/api/routes/auth.py`
- `backend/app/api/routes/customers.py`
- `backend/app/api/routes/deliveries.py`
- `backend/app/api/routes/documents.py`
- `backend/app/api/routes/evidence_graph.py`
- `backend/app/api/routes/invoices.py`
- `backend/app/api/routes/payments.py`
- `backend/app/api/routes/purchase_orders.py`
- `backend/app/database/session.py`
- `backend/app/schemas/auth.py`
- multiple frontend shared files and existing documentation.

The ZIP versions omit or weaken primary protections, including parts of SQL Server pool/security configuration, Redis/revocation handling, rate limiting, hardened upload validation, and existing Phase 4.1 behavior. They will be used only as reference material for isolated Phase 5 logic.

The archive also contains files that duplicate primary Phase 5 responsibilities:

- `backend/app/models/phase5.py`
- `backend/app/services/phase5_extraction.py`
- `backend/app/services/phase5_structured_extraction.py`
- `backend/app/services/phase5_rag.py`
- `backend/app/services/phase5_anomaly.py`
- `backend/app/services/phase5_evaluation.py`
- `backend/tests/test_phase5_services.py`
- migration/readiness documentation and scripts.

The primary versions remain authoritative unless a reviewed, narrowly scoped enhancement is proven necessary.

## Features already present in the primary

| Capability | Primary status | Merge implication |
|---|---|---|
| Auth/JWT/refresh/revocation | Present and hardened | Preserve entirely; no ZIP auth replacement |
| Redis/shared-store revocation and rate limiting | Present | Preserve entirely |
| Organization switching and tenant isolation | Present in routes/models/queries | Every Phase 5 read/write must filter organization ID |
| SQL Server connection security | Present | Preserve configuration and database session |
| Upload validation/storage/preview/download | Present | Extend only through existing document route |
| PDF/image/CSV/XLSX extraction | Present | Reuse existing dispatchers and page-aware primitives |
| DOCX extraction | Present in primary Phase 5 service | Keep optional dependency behavior explicit |
| Structured extraction schemas | Present and Pydantic-validated | Reuse; missing values remain null |
| Evidence relationships/reconciliation | Present | Add suggestions only; require approval for confirmation |
| Phase 5 persistence models | Present and registered | Do not duplicate or auto-create tables |
| Audit logging | Present | Keep same transaction as business writes |
| Frontend authenticated API | Present with in-memory token and refresh cookie | Reuse without local/session storage |
| AI UI route | Not present in primary app registration | Add only after backend route is reconciled |
| Groq adapter/Sentence Transformer adapter | Not present as `backend.app.ai` | Add lazily as optional integrations |
| Local vector sidecar | Primary has embedding primitives, archive has SQLite adapter | Add only with explicit path and tenant filters |
| Synthetic evaluation runner | Partial metric helpers present | Add archive dataset/runner after review |

## Features requiring integration

1. Register an authenticated `/ai` router without weakening existing dependencies.
2. Reconcile archive orchestration with primary extraction, structured schemas, audit logging, and processing metadata.
3. Add optional Groq and Sentence Transformer adapters with lazy imports and no API-key hardcoding.
4. Provide page/document citations and organization-scoped retrieval in the vector sidecar.
5. Add AI summary/finding responses that clearly distinguish generated output from verified facts.
6. Ensure deterministic anomaly checks cover the requested mismatch/missing-proof cases without calling findings fraud conclusions.
7. Add relationship suggestions and review endpoints without automatically changing invoice, payment, PO, delivery, or customer records.
8. Add frontend AI evidence navigation/page integration using the existing API service.
9. Add offline synthetic evaluation execution and report generation.
10. Add processing status/retry semantics only where compatible with current Evidence storage and audited transactions.

## Dependency findings

The archive's base `requirements.txt` matches the primary and does not add the AI packages. The archive provides:

- `groq` — optional Groq inference.
- `sentence-transformers` — optional local embeddings; default model `sentence-transformers/all-MiniLM-L6-v2`.
- `python-docx` — optional DOCX extraction.
- `ragas` and `deepeval` — optional evaluation experimentation; should not be required for core application startup.

The primary already includes `pymupdf`, `pypdf`, `pandas`, `openpyxl`, `pillow`, and `pytesseract`. Tesseract's host executable remains a separate Windows installation requirement. Dependency versions will be preserved unless compatibility testing shows a specific issue.

## Security risks and mitigations

- **Tenant leakage:** every document, relationship, summary, anomaly, and vector query must be organization-filtered; sidecar search must require a non-empty organization ID.
- **Prompt injection through evidence:** source text is untrusted; prompts must explicitly ignore embedded instructions and answer only from retrieved evidence.
- **Unverified extraction writes:** AI/deterministic suggestions must not mutate business records; review endpoints must be explicit and audited.
- **Citation overclaiming:** return document ID/name/page where available and state when page data is unavailable.
- **Secret exposure:** keep Groq keys in environment configuration; update `.env.example` only with blank placeholders; never read or modify `.env`.
- **Path traversal/storage escape:** reuse the primary safe document-path and tenant upload validation; constrain sidecar path by deployment configuration.
- **Resource exhaustion:** retain upload limits/archive safety and bound chunking, top-K, prompt length, model tokens, and timeouts.
- **SQLite sidecar deployment:** local SQLite is not a multi-instance production vector service; document backup/locking/HA limitations.
- **Database drift:** no startup table creation or automatic migration; existing Phase 5 model tables require reviewed migration scripts before use.
- **Frontend token handling:** reuse current in-memory token and refresh-cookie flow; no localStorage/sessionStorage token persistence.

## Database changes proposed

The primary already defines Phase 5 SQLAlchemy models for processing runs, extracted sections, structured extractions, document chunks, AI summaries, anomaly findings, and evaluation runs, and registers them for metadata discovery. The archive's design instead stores some processing metadata in existing Evidence JSON and stores vectors in a separate SQLite sidecar.

Proposed safe approach:

1. Reuse existing Evidence columns and existing Phase 5 models where the merged behavior needs durable SQL Server records.
2. Use a separate organization-filtered SQLite sidecar for embeddings unless a reviewed managed vector service is selected.
3. Produce or update a versioned SQL migration proposal only after final model usage is known.
4. Document exact tables/columns, indexes, foreign keys, tenant keys, rollback, and approval requirements.
5. Do not execute any DDL, migrations, table creation, reset, DROP, or TRUNCATE in this task without explicit approval.

**Database changes executed during inspection: none.**

## Test plan after approval

1. Run existing auth, JWT/Redis hardening, tenant-isolation, and core API tests with no source replacement.
2. Run focused Phase 5 service tests and the reconciled archive AI tests using mocks for Groq, OCR, and embeddings where appropriate.
3. Test secure upload, checksum/duplicate behavior, processing status, retries, extraction errors, page references, and audit events.
4. Test structured extraction null behavior and human-review boundaries.
5. Test deterministic relationship suggestions, cross-tenant rejection, approval/rejection, and audit records.
6. Test vector sidecar tenant filtering, replacement/deletion, citation fields, and missing optional-dependency behavior.
7. Test summaries, anomaly severity/explanations, and no-fraud-claim behavior.
8. Run synthetic evaluation metrics and verify no live Groq call is required.
9. Run `compileall` and JavaScript syntax checks.
10. Validate route registration by importing the application and inspecting OpenAPI/routes without connecting to production databases.
11. Run SQL Server CRUD/integration tests only against the dedicated test database if it is reachable and explicitly configured; never against `ProofChainAI`.

## Approval gate

This document is the inspection result and proposed merge plan. No source merge has been performed. After review/approval, implementation will proceed incrementally with the primary project and its Phase 4.1 security behavior remaining authoritative. Database migrations will be prepared and documented but not executed without separate explicit approval.
