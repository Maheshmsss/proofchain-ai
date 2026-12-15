# ProofChain AI — Phase 6 Pre-Implementation Audit

**Audit Date:** 2026-12-12  
**Project Directory:** `D:\proofchain-ai`  
**Target:** Model Context Protocol (MCP) Integration (Phase 6.1 – 6.11)  

---

## 1. Existing Architecture Overview

ProofChain AI consists of a FastAPI backend (`backend/main.py`) backed by Microsoft SQL Server (`pyodbc` + SQLAlchemy ORM) and a vanilla HTML/CSS/JavaScript frontend (`frontend/`). Two empty package scaffolding directories already exist from earlier setup: `backend/app/mcp/__init__.py` and `backend/app/agents/__init__.py`, along with `backend/app/observability/__init__.py`.

### Runtime & Dependency Audit
- **Python Environment:** `D:\proofchain-ai\venv\Scripts\python.exe` (`Python 3.14.0`).
- **Currently Installed Core Dependencies:** `fastapi==0.165.2`, `SQLAlchemy==2.1.10`, `pydantic==2.14.4`, `pyodbc==5.5.0`, `PyJWT==2.10.1`, `argon2-cffi==23.1.0`, `pymupdf==2.2`, `openpyxl==3.1.5`, `pillow==13.0.0`, `pytesseract==0.3.13` (Tesseract `5.5.3.20260724`), `numpy==2.5.5`, `httpx2==2.18.1`, `pytest==9.2.0`.
- **Phase 6 Packages Missing Prior to Implementation:** `fastmcp`, `mcp`, `langgraph`, `langchain-core` are **not** currently installed. PyPI dry-run resolution against Python `3.14.0` confirmed clean resolution with no dependency conflicts for:
  - `fastmcp==4.2.8` (`fastmcp-slim==4.2.8`)
  - `mcp==2.3.0` (`mcp-types==2.3.0`)
  - `langgraph==1.3.2` (`langchain-core==1.9.4`, `langgraph-checkpoint==4.3.2`, `langgraph-prebuilt==1.1.3`)
- **Pre-Existing Optional/Production Dependency Gaps:** `groq`, `sentence-transformers`, `faiss-cpu`, `python-docx`, and `redis` are not installed in `venv`. Production guards intentionally fail closed (`HTTP 503` / `EmbeddingUnavailable` / `SharedStoreUnavailableError`) when unavailable in `PROOFCHAIN_ENV=production`.
- **Containerization:** No `Dockerfile` or `docker-compose.yml` exists in the repository yet (to be added cleanly for MCP remote/Docker deployment without breaking local startup).

---

## 2. Existing Database Schema (`19` ORM Tables)

Registered in `backend/app/database/base.py`:
- **Authentication & Multi-Tenancy (`backend/app/models/organization.py`):** `organizations`, `users`, `organization_memberships` (`role IN ('owner', 'admin', 'analyst', 'viewer')`).
- **Core Business & Audit (`backend/app/models/`):** `customers`, `purchase_orders`, `invoices`, `deliveries`, `payments`, `evidence`, `evidence_relationships`, `audit_logs`. *(Main `ProofChainAI` database still requires operator-approved migrations `001` & `002`; integration testing runs against `ProofChainAI_Test` or rolled-back transactions.)*
- **Phase 5 Evidence Intelligence (`backend/app/models/phase5.py`):** `document_metadata`, `document_processing_runs`, `extracted_sections`, `structured_extractions`, `document_chunks`, `ai_summaries`, `anomaly_findings`, `ai_evaluation_runs`.

---

## 3. Existing API Surface (`65` OpenAPI Paths)

- **Health & Root:** `/`, `/health`, `/ready` (`backend/main.py`)
- **Authentication & Organizations (`/auth/*`):** `register`, `login`, `refresh`, `me`, `organizations`, `switch-organization`, `logout`, `logout-all`
- **Core CRUD:** `/customers/*`, `/invoices/*`, `/payments/*`, `/deliveries/*`, `/purchase-orders/*`
- **Documents:** `/documents/upload`, `/documents/upload-batch`, `/documents/`, `/documents/{id}`, `/documents/{id}/status`, `/documents/{id}/pages`, `/documents/{id}/download`, `/documents/{id}/preview`, `/documents/{id}/extract`, `/documents/{id}/retry`, `/documents/{id}/archive`
- **Reconciliation, Graph & Reports:** `/investigations/*`, `/reports/summary`, `/audit-logs/*`, `/reconciliation/delivery-challan/{purchase_order_id}`, `/missing-proof/{purchase_order_id}`, `/evidence-graph/*`
- **Phase 5 AI Endpoints:** `/ai/extractions/*`, `/ai/search/*`, `/ai/summaries/*`, `/ai/anomalies/*`, `/ai/evaluation/*`

---

## 4. Existing Authentication, RBAC & Tenant Isolation

- **JWT & Revocation (`backend/app/auth/security.py`, `redis_store.py`):** HS256 JWTs carry `sub` (user ID), `org` (organization ID), `role`, `type` (`access`/`refresh`), `jti`, `iat`/`iat_ts`, and `exp`. Secrets validate >=32 chars and reject placeholders in production; zero-downtime key rotation supported via `PROOFCHAIN_JWT_PREVIOUS_SECRETS`. JTI revocation + user-level `logout-all` (`rev:user:<id>`) fail closed in production if Redis is unavailable.
- **User Context Validation (`backend/app/api/routes/auth.py::get_current_user`):** Decodes JWT -> verifies active `User(is_active == 1)` -> verifies active `OrganizationMembership(user_id, organization_id)` in database -> returns `UserResponse(id, email, full_name, organization_id, role)`. Client-supplied organization IDs are never trusted unless backed by verified DB membership.
- **RBAC Policy:**
  - `viewer`: read-only operations.
  - `analyst`: read operations plus analytical POST actions (e.g., extraction, RAG query, summaries, anomaly scan), blocked from `PUT`/`PATCH`/`DELETE` mutations and admin evaluation routes.
  - `admin` / `owner`: full organization-scoped reads, writes, approvals, destructive actions, and `/ai/evaluation/*`.
- **Tenant Isolation:** Every business query, upload storage path (`UPLOAD_DIR/org_<id>/`), vector file (`org_<id>.json`), RAG retrieval hit filter, summary, and anomaly record scopes explicitly by `organization_id`.

---

## 5. Existing Reusable Services & Functions

| Domain | Reusable Module & Functions |
|---|---|
| **Auth & Security** | `backend/app/auth/security.py` (`decode_token`, `RevokedTokenError`), `backend/app/auth/rate_limit.py` (`enforce_auth_rate_limit`), `backend/app/api/routes/auth.py` (`_find_membership`) |
| **Audit Logging** | `backend/app/services/audit_service.py` (`create_audit_log`) |
| **DB Sessions** | `backend/app/database/session.py` (`get_db`, `get_engine`), `backend/app/database/base.py` |
| **Documents & OCR** | `backend/app/services/document_ingestion_service.py` (`safe_document_path`, `has_table`), `backend/app/services/document_extraction_service.py` (`process_document_extraction`) |
| **Structured Extraction** | `backend/app/services/phase5_structured_extraction.py` (`extract_structured_for_document`, `serialize_structured_extraction`) |
| **RAG & Embeddings** | `backend/app/rag/retrieval_service.py` (`answer_evidence_question`), `backend/app/rag/vector_store_service.py` (`search_vectors`), `backend/app/services/phase5_rag.py` (`get_embedding_provider`), `backend/app/integrations/groq_client.py` (`GroqClient`, `sanitize_untrusted_text`, `wrap_untrusted_context`) |
| **Evidence Graph & Matching** | `backend/app/reconciliation/evidence_graph_service.py` (`get_evidence_connections`), `backend/app/reconciliation/missing_proof_service.py` (`detect_missing_proof_for_purchase_order`), `backend/app/services/evidence_matching_service.py` (`generate_intelligent_suggestions`) |
| **Summaries & Anomalies** | `backend/app/services/ai_summary_service.py` (`generate_document_summary`, `generate_invoice_evidence_or_investigation_summary`, `list_summaries`, `serialize_summary`), `backend/app/services/anomaly_detection_service.py` (`run_anomaly_scan`, `list_anomalies`, `serialize_anomaly`) |
| **Evaluation** | `backend/app/evaluation/ai_evaluation_service.py` (`run_and_store_evaluation`, `list_evaluation_runs`) |

### Gaps Identified Before Implementation
1. **Reports & Investigations logic is currently inline inside FastAPI routes** (`backend/app/api/routes/reports.py` and `investigations.py`) and **CRUD reads** are inline inside route handlers (`customers.py`, `invoices.py`, etc.). To prevent duplicating logic in MCP tools, shared **read-only repository/query service helpers** will be extracted cleanly (or shared between routes and MCP read tools) without breaking route contracts.
2. **LangGraph (`backend/app/agents/`) is currently an empty placeholder**: Must build a clean LangGraph MCP client & stateful workflow reusing `GroqClient`, existing JWT/tenant validation, dynamic MCP tool discovery, timeouts/retries, and `MemorySaver` thread persistence without adding OpenAI dependencies.

---

## 6. Recommended Phase 6 MCP Architecture

### Module Layout (`backend/app/mcp/` & `backend/app/agents/`)
- **Files to Create:**
  - `backend/app/services/core_query_service.py` — Shared read-only, tenant-isolated repository/query layer for customers, invoices, POs, payments, deliveries, financial summary, and evidence summary (reused by both FastAPI routes where clean and MCP tools).
  - `backend/app/mcp/auth.py` — Reuses `decode_token()` + DB `User` + `OrganizationMembership` verification (`authenticate_mcp_token`), RBAC permission checks (`authorize_mcp_role`), input/size limits, and fail-closed HTTP/ASGI Bearer middleware + stdio/context credential resolver.
  - `backend/app/mcp/audit.py` — Safe structured MCP audit & telemetry logger (`AuditLog` persistence in SQLAlchemy + secret-scrubbed structured logs for user, org, tool name, duration, decision, safe error category).
  - `backend/app/mcp/server.py` — Dedicated `FastMCP` server factory (`create_mcp_server`), health endpoint, graceful lifecycle, and CLI entrypoint (`python -m backend.app.mcp.server`).
  - `backend/app/mcp/tools_database.py` — 12 read-only SQL/ORM database MCP tools (`list_customers` .. `get_evidence_summary`).
  - `backend/app/mcp/tools_documents.py` — 8 document & evidence MCP tools (`search_documents` .. `get_document_processing_status`).
  - `backend/app/mcp/tools_rag.py` — 4 RAG MCP tools (`search_evidence_rag`, `search_document_rag`, `retrieve_relevant_chunks`, `get_rag_sources`).
  - `backend/app/mcp/tools_ai.py` — 6 AI intelligence MCP tools (`generate_evidence_summary` .. `get_ai_evaluation_results`).
  - `backend/app/mcp/resources.py` — Authenticated, tenant-isolated MCP resources (`proofchain://customers`, `invoices`, `purchase-orders`, `evidence`, `documents`, `anomalies`).
  - `backend/app/mcp/prompts.py` — Reusable MCP prompt templates (`invoice_analysis`, `evidence_analysis`, `financial_summary`, `document_review`, `anomaly_explanation`) with untrusted-document prompt-injection boundaries.
  - `backend/app/agents/mcp_client.py` — Dynamic MCP tool discovery + LangChain/LangGraph `StructuredTool` adapter with timeouts, safe retries, deduplication, and fail-closed Bearer credential forwarding.
  - `backend/app/agents/proofchain_agent.py` — LangGraph state graph workflow (tool-selection planner via Groq / deterministic intent fallback when `GROQ_API_KEY` is unset, tool invocation via MCP client, evidence-grounded synthesis, thread checkpointing).
  - `Dockerfile.mcp` & `docker-compose.mcp.yml` (or root `Dockerfile` / `docker-compose.yml` documentation) + Phase 6 tests & docs.
- **Files to Modify:**
  - `backend/app/core/config.py` — Add MCP configuration helpers (`MCP_SERVER_NAME`, `MCP_TRANSPORT`, `MCP_HOST`, `MCP_PORT`, `MCP_AUTH_ENABLED`, `MCP_REQUEST_TIMEOUT`, `MCP_MAX_REQUEST_SIZE`, `MCP_LOG_LEVEL`).
  - `.env.example` — Append documented Phase 6 `MCP_*` placeholders (never touching `.env`).
  - `backend/app/api/routes/reports.py` (optional thin delegation to `core_query_service`) — Preserve exact OpenAPI route & JSON response contracts.
  - `requirements.txt` — Document Phase 6 MCP + LangGraph dependencies accurately.

---

## 7. Security Risks & Integration Mitigations

| Risk | Mitigation in Phase 6 Design |
|---|---|
| **Unauthenticated remote MCP transport** | Fail closed when `MCP_AUTH_ENABLED` is true (mandatory in production): remote HTTP/SSE/Streamable-HTTP transport validates JWT Bearer token via Phase 4.1 `decode_token` + DB membership check before listing/calling tools/resources. |
| **Tenant ID / Org ID spoofing via tool args** | Tool parameters intentionally **exclude** client-controlled `organization_id` override (or reject mismatch); tenant scope is derived exclusively from the verified JWT `org` claim + DB `OrganizationMembership`. |
| **Cross-tenant IDOR on ID lookups** | Every lookup (`get_invoice_details`, `get_document_details`, etc.) filters `.filter(Model.id == id, Model.organization_id == org_id)` and returns uniform not-found/denied without leaking existence. |
| **Path traversal / private storage leak** | Document MCP tools strip/omit raw filesystem `file_path`, return metadata & authorized API preview paths (`/documents/{id}/preview`), and reuse `safe_document_path`. |
| **Prompt injection in RAG/Prompts** | Prompts and RAG MCP tools enforce `wrap_untrusted_context` / `sanitize_untrusted_text` and ground answers strictly on retrieved chunks. |
| **Sensitive data in logs/audit** | `backend/app/mcp/audit.py` scrubs tokens, passwords, secrets, and raw document bodies, logging only user email/ID, org ID, tool name, latency, status, and safe error category. |
| **Database safety** | No DDL run on `ProofChainAI`; MCP database tools are strictly read-only SQLAlchemy ORM queries with parameterized `.filter()` and bounded `limit`/`offset`. |
