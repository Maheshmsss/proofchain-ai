# ProofChain AI — Phase 5 API Documentation

All endpoints require `Authorization: Bearer <access_token>` and enforce organization isolation and `require_business_role` RBAC (`GET`: all roles; `POST`: `analyst`/`admin`/`owner`; `PUT`/`PATCH`/`DELETE`: `admin`/`owner`).

## Phase 5.1 & 5.2 — Documents & Extraction

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/documents/upload` | Analyst+ | Upload single PDF, PNG, JPG/JPEG, TIF/TIFF, DOCX, XLSX, CSV, or TXT with MIME/signature/bomb/malware/SHA-256 duplicate checks |
| POST | `/documents/upload-batch` | Analyst+ | Multi-file upload returning per-file uploaded metadata and errors |
| GET | `/documents/` | Member | List organization documents |
| GET | `/documents/{document_id}` | Member | Retrieve document metadata |
| GET | `/documents/{document_id}/status` | Member | Check processing status, SHA-256 checksum, byte size, page count, retry count, and safe error summary |
| GET | `/documents/{document_id}/pages` | Member | Retrieve page-by-page extracted text, method, confidence, and page status |
| GET | `/documents/{document_id}/download` | Member | Download file with `X-Content-Type-Options: nosniff` |
| GET | `/documents/{document_id}/preview` | Member | Inline preview with `sandbox` CSP and `nosniff` |
| POST | `/documents/{document_id}/extract` | Analyst+ | Run page-preserving text/OCR extraction (`?background=true` queues background job) |
| POST | `/documents/{document_id}/retry` | Analyst+ | Retry failed extraction safely |
| PATCH | `/documents/{document_id}/archive` | Admin/Owner | Mark document `archived` and record audit log |
| DELETE | `/documents/{document_id}` | Admin/Owner | Cascading delete of file, DB metadata/pages/extractions/chunks/relationships, and vectors |

## Phase 5.3 — Structured Extraction

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/ai/extractions/{document_id}` | Analyst+ | Extract validated Invoice, Purchase Order, Payment, or Delivery fields (deterministic + optional Groq LLM) |
| GET | `/ai/extractions/{document_id}` | Member | List structured extraction versions and field source references |
| PUT | `/ai/extractions/{extraction_id}/review` | Admin/Owner | Confirm or reject and edit extracted fields without modifying business tables |

## Phase 5.4 — Evidence Relationship Intelligence

| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/evidence-graph/intelligent-suggestions` | Member | Generate scored document-to-document and document-to-record relationship candidates |
| POST | `/evidence-graph/intelligent-suggestions/accept` | Admin/Owner | Confirm suggestion into `EvidenceRelationship` (`verified`) with audit log |
| POST | `/evidence-graph/intelligent-suggestions/reject` | Admin/Owner | Reject suggestion (`rejected`) with audit log |

## Phase 5.5 — RAG Evidence Search

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/ai/search/index/{document_id}` | Analyst+ | Chunk, embed (384-d), and idempotently index document vectors |
| POST | `/ai/search/query` | Analyst+ | Natural-language evidence Q&A returning grounded answer and citations with `/documents/{id}/preview` links |
| DELETE | `/ai/search/index/{document_id}` | Admin/Owner | Delete document vectors and chunk rows |

## Phase 5.6 — AI Summaries

| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/ai/summaries/` | Member | List organization summaries (`?summary_type=...`) |
| POST | `/ai/summaries/document/{document_id}` | Analyst+ | Generate grounded document summary (`confirm_overwrite` required if already approved) |
| POST | `/ai/summaries/evidence/{invoice_id}` | Analyst+ | Generate evidence-completeness summary for an invoice |
| POST | `/ai/summaries/investigation/{invoice_id}` | Analyst+ | Generate consolidated investigation summary for an invoice |
| PATCH | `/ai/summaries/{summary_id}/review` | Admin/Owner | Confirm or reject an AI summary |

## Phase 5.7 — Anomaly Detection

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/ai/anomalies/scan` | Analyst+ | Run deterministic multi-entity inconsistency scan |
| GET | `/ai/anomalies/` | Member | List findings (`?status=...&severity=...`) |
| PATCH | `/ai/anomalies/{finding_id}/review` | Admin/Owner | Mark finding `resolved` or `dismissed` with audit log |

## Phase 5.8 — AI Evaluation

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/ai/evaluation/run` | Admin/Owner | Execute offline synthetic evaluation suite and persist metrics |
| GET | `/ai/evaluation/runs` | Admin/Owner | Retrieve evaluation history and metrics |
