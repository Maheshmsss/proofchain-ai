# ProofChain AI — Phase 5 Database Changes

> **Safety status:** Migration scripts are drafted and reviewed **only**. Neither `ProofChainAI` nor `ProofChainAI_Test` was altered automatically.

## 1. Proposed Tables (`scripts/migrations/002_phase5_evidence_intelligence.sql`)

All Phase 5 persistence models in [phase5.py](./backend/app/models/phase5.py) live in separate tenant-owned tables rather than altering existing legacy tables (`customers`, `purchase_orders`, `invoices`, `deliveries`, `payments`, `evidence`, `evidence_relationships`, `audit_logs`):

| Table | Purpose | Key Constraints |
|---|---|---|
| `document_metadata` | Original filename, uploader, MIME type, byte size, SHA-256 checksum, lifecycle status, page count | `uq_document_metadata_document`, `uq_document_metadata_org_checksum` |
| `document_processing_runs` | Extraction attempt history, status, timestamps, safe error code/message | FK `organization_id`, `document_id` |
| `extracted_sections` | Page-level extracted text, method, confidence, source/error reference | FK `organization_id`, `document_id` |
| `structured_extractions` | AI-extracted & user-reviewed JSON payloads, field provenance, model/schema version | FK `organization_id`, `document_id` |
| `document_chunks` | Persisted RAG chunk text, SHA-256 hash, embedding model/dimension, vector key | `uq_document_chunk_hash`, unique `vector_key` |
| `ai_summaries` | Document/evidence/investigation summaries, citations JSON, model/prompt version, approval status | FK `organization_id`, `document_id` |
| `anomaly_findings` | Deduplicated deterministic anomaly records, severity, explanation, review metadata | `uq_anomaly_finding_key (organization_id, finding_key)` |
| `ai_evaluation_runs` | Stored evaluation metrics, failed cases, recommendations, model/dataset metadata | FK `organization_id` |

## 2. Dependencies & Rollback

- **Prerequisite:** [001_multi_tenant_ownership_and_uniqueness.sql](./scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql) (which creates `organizations`, `users`, `organization_memberships`, backfills `organization_id`, and sets composite uniqueness) must be approved and executed after database backup before applying `002_phase5_evidence_intelligence.sql`.
- **Rollback:** [002_rollback.sql](./scripts/migrations/002_rollback.sql) drops only the 8 Phase 5 tables in reverse dependency order without touching legacy business tables.
