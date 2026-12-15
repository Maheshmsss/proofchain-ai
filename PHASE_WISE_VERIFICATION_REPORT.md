# PHASE-WISE VERIFICATION REPORT — PROOFCHAIN AI

- **Audit date:** 2026-12-12
- **Auditor role:** AI pre-deployment verification (read-only in production, isolated test data only)
- **Target:** `D:\proofchain-ai - Copy` (FastAPI backend + static vanilla JS frontend)
- **Environment:** Windows 10 Pro 10.0.19045, Python 3.14.0 (`venv`), SQL Server 2025 (17.0.1165.4), ODBC Driver 18, Tesseract 5.5.3
- **Databases:** `ProofChainAI` (production — not read, not written, not migrated) and `ProofChainAI_Test` (isolated test database used for all DB-backed verification)
- **Final readiness:** **C — functionally complete and security-hardened, but not production-deployable until the blockers in `KNOWN_ISSUES_AND_BLOCKERS.md` are closed**

Status vocabulary used in this report:

| Term | Meaning |
| --- | --- |
| **Implemented** | Code/artefact exists in the repository (read and reviewed). |
| **Tested** | Exercise was actually executed against the running system or test database. |
| **Verified** | Tested with observable evidence (HTTP response, DB row, UI state, log line) and the result matched the expected control. |

Nothing in this report is marked *Verified* without an executed command or an observed response.

---

## Stage 1 — Repository discovery and architecture mapping

**Implemented / Verified**

- Repository tree mapped: 154 Python files, 11 frontend JavaScript modules, 29 existing Markdown documents, `scripts/` operational helpers, `scripts/migrations/001…002`, `docker-compose.mcp.yml`, `requirements.txt`, `requirements-dev.txt`, `.env.example`.
- No `.env` file exists. Only `.env.example` is present. Configuration therefore runs on code defaults, which point the database name at production `ProofChainAI` unless `PROOFCHAIN_DB_NAME` is overridden.
- No git repository (`Is directory a git repo: no`); all changes are working-tree only and cannot be reverted with git. This is a release-management risk recorded in `KNOWN_ISSUES_AND_BLOCKERS.md`.

Architecture confirmed by reading `backend/main.py`, `backend/app/core/config.py`, `backend/app/database/session.py`, `backend/app/auth/*`, `backend/app/models/*`, `backend/app/services/*`, `backend/app/rag/*`, `backend/app/mcp/*`, and `frontend/js/*`:

- FastAPI app factory `create_app()` with 19 routers, CORS middleware, security header middleware, `/health` liveness, `/ready` DB readiness.
- 65 OpenAPI paths (`app.openapi()["paths"]` = 65), confirmed live.
- Multi-tenant model: `organizations`, `users`, `organization_memberships` (roles `owner`, `admin`, `analyst`, `viewer`), plus `organization_id` on business tables.
- Phase 5 intelligence: anomaly detection, AI summaries, RAG vector store/retrieval, structured extraction, evaluation framework.
- Phase 6 MCP server (`fastmcp` 4.2.8) with 30 tools, resources, prompts, JWT auth, RBAC, tenant binding, audit logging.

## Stage 2 — Environment and dependency verification

**Tested / Verified**

| Check | Command | Result |
| --- | --- | --- |
| Python | `.\venv\Scripts\python.exe --version` | Python 3.14.0 |
| Dependency consistency | `python -m pip check` | `No broken requirements found.` |
| SQL Server service | `Get-Service MSSQLSERVER` | `Running` |
| SQL Server version | `SELECT @@VERSION` (test DB) | Microsoft SQL Server 2025 (RTM-GDR) 17.0.1165.4 |
| ODBC drivers | `Get-OdbcDriver` | ODBC Driver 17 and **18** present |
| OCR engine | `tesseract --version` | tesseract v5.5.3.20260724 / leptonica-1.87.0 |
| Redis service | service enumeration | **absent** (no local Redis; live Redis integration not testable) |

Installed major versions: fastapi 0.165.2, starlette 1.10.0, uvicorn 0.56.0, pydantic 2.14.4, SQLAlchemy 2.1.10, pyodbc 5.5.0, PyJWT 2.10.1, argon2-cffi 23.1.0, python-multipart 0.0.34, pymupdf 2.2, openpyxl 3.1.5, pillow 13.0.0, pytesseract 0.3.13, numpy 2.5.5, httpx 0.29.0, pytest 9.2.0, fastmcp 4.2.8, mcp 2.3.0, langgraph 1.3.2, langchain-core 1.9.4.

`requirements.txt` pins differ from what was tested (see `DEPENDENCY_COMPATIBILITY_REPORT.md`). Missing optional dependencies: `sentence-transformers`, `faiss-cpu`, `groq`, `redis`/`redis-py`, `alembic`, `ragas`, `deepeval`, `python-docx`, `pandas`, `pypdf`.

## Stage 3 — Database safety and schema state

**Tested / Verified (test DB only)**

- Production `ProofChainAI` was **not queried, not written, not migrated**. Only the database name was observed from the server catalogue during discovery.
- All DB-backed runs used `PROOFCHAIN_DB_NAME=ProofChainAI_Test` and `PROOFCHAIN_DB_SERVER=localhost`.
- Pre-state of `ProofChainAI_Test`: 11 legacy tables; all Phase 5 tables absent; business rows essentially empty apart from synthetic audit/login rows.
- `scripts/inspect_migration_readiness.py` executed against the test DB: auth tables present; ownership columns present but nullable; **zero** null ownership rows in business tables; unique constraints on document numbers were still **global** (legacy), not `(organization_id, number)`.
- Reviewed `scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql` and `002_phase5_evidence_intelligence.sql`. Migration 002 is guarded (`IF OBJECT_ID … IS NULL`), wraps all DDL in one transaction (`SET XACT_ABORT ON; BEGIN TRANSACTION … COMMIT`), and is non-destructive.
- **Migration 002 was applied to `ProofChainAI_Test` only** during this audit to allow live Phase 5 verification. Result: 8 tables created — `document_metadata`, `document_processing_runs`, `extracted_sections`, `structured_extractions`, `document_chunks`, `ai_summaries`, `anomaly_findings`, `ai_evaluation_runs` (19 tables total in the test DB). Rollback script `002_rollback.sql` was not needed/not run.
- Confirmed behaviour change after migration: duplicate document upload returned `409 Duplicate document already uploaded (document_id=4)`.
- **Production remains un-migrated**: neither 001 nor 002 has been applied there. This is the single largest deployment blocker.

## Stage 4 — Backend startup, health, and API surface

**Tested / Verified**

Started with:

```powershell
$env:PROOFCHAIN_DB_NAME='ProofChainAI_Test'
$env:PROOFCHAIN_DB_SERVER='localhost'
$env:PROOFCHAIN_JWT_SECRET='<32+ char test secret>'
$env:PROOFCHAIN_ENV='development'
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Observed:

- `GET /health` → `200 {"status":"ok","environment":"development"}`.
- `GET /ready` → `200 {"status":"ready","database":"available"}` against the test DB.
- `GET /openapi.json` reachable in development (65 paths); production disables docs by default (`get_enable_docs()` = `False` under `PROOFCHAIN_ENV=production`, verified in a subprocess).
- Security headers present on success and error responses: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: geolocation=(), microphone=(), camera=()`; `Cache-Control: no-store` on `/auth/*`.
- `GET /` returns the static welcome payload.

## Stage 5 — Authentication, RBAC, and tenant isolation

**Tested / Verified**

- Registration, login, refresh rotation, reuse detection, logout, logout-all, organization listing and switching exercised over HTTP.
- Negative cryptography checks (all `401`): missing token, garbage token, `alg=none` token, wrong-signature token, valid signature with unknown subject, forged `org` claim, refresh token used as access token, expired token.
- `alg` is pinned to HS256 and JWT secret validation fails closed in production (minimum 32 chars, placeholder/entropy checks).
- Refresh-token rotation issues a new cookie and the **replayed** old token is rejected with `401`; replay also triggers `revoke_user_tokens(user_id)` which invalidated the access token used by the test client (observed as a subsequent `401`), i.e. global session invalidation on reuse — correct.
- Logout regression (the one confirmed defect fixed during this audit): a logout whose request carries a refresh cookie belonging to **another user** no longer revokes that cookie and no longer raises `403`. Verified live: own access token revoked (`401` afterwards), stale cookie cleared (`Max-Age=0`), response `200 {"message":"Logged out successfully"}`. This case is also covered by `backend/tests/test_phase6_mcp.py` (passing).
- Logout-all revokes access and refresh (`401` for both afterwards); logout without a token returns `401`.
- RBAC verified with a synthetic `viewer` membership inserted into the test DB and removed afterwards: viewer read `200`; viewer create/delete `403`; viewer AI evaluation `403` (endpoint additionally enforces owner/admin).
- Live two-tenant isolation (org 118 vs org 119, synthetic, removed afterwards):
  - tenant A customers `1`, tenant B customers `0`;
  - tenant A invoices `1`, tenant B invoices `0`;
  - B `GET /documents/1` → `404`; B `DELETE /customers/97` → `404`; B `GET /documents/1/download` → `404`;
  - B RAG query → `200`, `grounded=false`, `retrieved_chunks=0`.
  - Result: **`TENANT_ISOLATION_LIVE_PASS`**.

## Stage 6 — Core business CRUD and financial roll-ups

**Tested / Verified**

Full chain created live in the test DB through the UI and HTTP API:

| Entity | Reference | Result |
| --- | --- | --- |
| Customer | Acme Steel Logistics (id 97) | UI create `201` |
| Purchase order | PO-E2E-1001 (id 61) | UI create `201`; invalid customer first attempt correctly `404` |
| Invoice | INV-E2E-2001 (id 52) | UI create `201` |
| Payment | PAY-E2E-3001 (id 35), 100 000 of 250 000 | API `201`; audit row written in the same transaction |
| Delivery | DEL-E2E-4001 (id 35), 40 units | API `201` |
| Document | e2e_invoice.pdf (id 1) | UI upload `200`, extraction `1 page` |

Roll-up checks after the payment:

- `GET /reports/summary` → `total_payments_received = 100000.0`, `total_outstanding_amount = 150000.0` (arithmetic correct).
- `GET /investigations/` → `total_paid_amount=100000.00`, `outstanding_amount=150000.00`.
- **Inconsistency found:** `payment_status` is copied from `invoices.status`, which is never updated when a payment is posted, so the same response says `"payment_status": "unpaid"` and `partially_paid_invoices: 0`. Recorded as a Medium business-logic issue (see `KNOWN_ISSUES_AND_BLOCKERS.md`), not silently changed.
- `GET /reconciliation/delivery-challan/61` → `404 No Delivery Challan is linked to this Purchase Order.` Correct semantics (it looks for a challan *document*), honest error message.
- Audit history records `CREATE` for Customer, PurchaseOrder, Invoice, Evidence, Payment, Delivery in the same transaction as each write; total audit rows grew as expected (67 at the end of the E2E chain).

## Stage 7 — Document ingestion, storage, and extraction

**Tested / Verified**

Negative upload matrix against `/documents/upload` (all rejected, no row persisted):

| Attempt | Response |
| --- | --- |
| Executable bytes named `.pdf` (`MZ…`) | `400 Uploaded file content does not match its extension` |
| Empty `.csv` | `400 Uploaded file is empty` |
| Unsupported extension `.exe` | `400 Unsupported file type` |
| `.pdf` name with `text/html` MIME | `400 Uploaded file MIME type does not match its extension` |
| Invalid category | `400 Invalid document category` |
| 10 MB + 2 KB body | `413 File size exceeds 10 MB limit` |
| Filename `../../../../evil-traversal.pdf` | `200`, stored as `evil-traversal.pdf` under `uploads/org_118/<uuid>.pdf` (UUID on disk, basename kept as display name) |
| Duplicate content (with `document_metadata` present) | `409 Duplicate document already uploaded (document_id=4)` |

Positive path: PDF upload → extraction (`embedded_pdf_text`, 1 page) → `GET /documents/{id}/pages` returns 1 page → `GET /documents/{id}/status` reflects `mime_type`, `file_size`, `sha256_checksum`, `page_count=1`, `processing_status=processed`. Deleting the document removed the row and artefact.

**Finding:** `DocumentResponse` includes the absolute server `file_path` (e.g. `D:\proofchain-ai - Copy\backend\app\uploads\org_118\….pdf`) in every document API response. The MCP document tools deliberately strip it (`test_phase6_mcp.py` asserts `"file_path" not in …`), so the REST layer is inconsistent with the MCP hardening. See `SECURITY_AUDIT_REPORT.md` (LOW).

Also observed: when `document_metadata` was absent (pre-migration test DB), duplicate detection silently degraded to "allow". Code handles the missing table gracefully, but the contract (`409` on duplicates) only holds after migration 002 — another reason 002 is mandatory.

## Stage 8 — RAG indexing, retrieval, citations

**Tested / Verified**

- `POST /ai/search/index/1` → `{"status":"indexed","chunks_indexed":1,"embedding_model":"hash-fallback:sentence-transformers/all-MiniLM-L6-v2","embedding_dimension":384}`.
- `POST /ai/search/query` with “What is the total amount on invoice INV-E2E-2001?” → `200`, `grounded=true`, 1 retrieved chunk, citation excerpt containing `Total Amount: INR 250000.00` and `similarity_score 0.546`; `preview_url` points at `/documents/1/preview`.
- Tenant isolation of retrieval verified (foreign tenant gets `grounded=false`, 0 chunks).
- Authorised-document re-check before serving chunks and prompt-injection sanitisation are present in `backend/app/rag/retrieval_service.py` / `services/phase5_rag.py` and exercised by the deterministic evaluation dataset (injection block rate 1.0).
- **Production blocker:** `get_embedding_provider()` raises when `PROOFCHAIN_ENV=production` and the backend resolves to `hash`; `sentence-transformers` is not installed on this host, so production RAG cannot run here. The evaluation itself records this honestly (`embedding_model` starts with `hash-fallback`, recommendation emitted).

## Stage 9 — MCP server verification

**Tested / Verified**

- `python -m backend.app.mcp.server --help` works; live streamable-HTTP server started on `127.0.0.1:8765` with `MCP_AUTH_ENABLED=true`.
- `GET /health` → `200 {"status":"ok","service":"proofchain-mcp","auth_enabled":true}`.
- Initialize with no token → `401`; with invalid token → `401`; with a valid owner JWT → `200` + `mcp-session-id`.
- `tools/list` → **30 tools** registered.
- Owner `tools/call list_customers` → tenant 118 data only.
- Spoofed `organization_id` argument → denied (`isError: true`; the tool schema rejects the extra argument with `ValidationError` before the middleware's explicit cross-org guard runs — layered defence; audit row `list_customers: error (ValidationError)`).
- Viewer role: `search_evidence_rag` → `Role 'viewer' is not authorized…`; `get_ai_evaluation_results` → same; `list_invoices` / `get_invoice_details` allowed and tenant-scoped.
- MCP audit rows persisted with `allow` / `deny` decisions and error categories.

## Stage 10 — Security controls

**Tested / Verified** — 44 automated probes; see `SECURITY_AUDIT_REPORT.md` for the full matrix. Highlights:

- CORS: evil origin preflight → `400`, no `Access-Control-Allow-Origin`; configured origin echoed exactly; wildcard never combined with credentials; production wildcard raises at startup.
- SQL injection payloads on search/query parameters returned `200` with only the caller's rows (ORM-parameterised; the endpoint simply ignores unknown `search` query parameters) and the table survived `'; DROP TABLE customers;--` (row count unchanged `1 → 1`).
- Rate limiting: login `401×7 → 429` with `Retry-After: 60`; register `409×5 → 429`; AI endpoints 20/min/IP+account (observed `429` in the RAG load probe); `X-Forwarded-For` spoofing ignored unless the peer is a configured trusted proxy.
- Upload hardening, path containment, malware-scan hook (ClamAV disabled by default), decompression-bomb checks reviewed and negative-tested.
- Production fail-closed controls verified in subprocesses: docs disabled, short/placeholder JWT secret rejected, wildcard CORS rejected, Redis required, `DB_ENCRYPT=false` rejected, `TrustServerCertificate=true` rejected, MCP auth cannot be disabled, refresh cookie `Secure`, HTTPS forced.

## Stage 11 — Performance smoke testing

**Tested** — local single-worker uvicorn, `httpx` with connection reuse; see `PERFORMANCE_TEST_REPORT.md`.

| Workload | Concurrency | p50 | p95 | Throughput |
| --- | --- | --- | --- | --- |
| `/health` sequential | 1 | 3.31 ms | — | ~300 req/s |
| `/health` | 5 | 7.65 ms | 11.73 ms | 605 req/s |
| `/health` | 10 | 14.22 ms | 32.80 ms | 573 req/s |
| `/customers/` (SQL Server + JWT) | 5 | 49.1 ms | 67.3 ms | 95.6 req/s |
| `/ai/search/query` | 3 | 45.8 ms | 57.8 ms | limited by 20/min AI limiter (2 succeeded, 10 × `429`) |

No memory/CPU profiling or sustained soak was run; results are indicative, not capacity-planning data.

## Stage 12 — Frontend verification

**Tested / Verified**

- All 11 JS modules pass `node --check` (Node v26.5.0).
- Served with `python -m http.server 5500`; registration, login, dashboard with live KPIs, customer creation, PO creation, invoice creation, document upload/extraction, RAG indexing, AI evaluation and audit log pages all exercised in the browser.
- Browser console contained only expected entries: `401 /auth/refresh` on first load (no session), `404 /purchase-orders/` from the deliberate invalid-customer attempt, `503 /ai/anomalies/scan` before migration 002. No uncaught JavaScript errors.
- Honest degradation confirmed: anomalies alert shows the migration-required message instead of fake data; settings page reports live `/health` and `/ready`.
- **Finding:** after a page reload the SPA returns to the login gate because the refresh cookie is `SameSite=lax` while the frontend (`127.0.0.1:5500`) and API (`127.0.0.1:8000`) are different sites. Same-origin deployment or `SameSite=None; Secure` on HTTPS is required for session restore. Recorded as a deployment configuration issue.

## Stage 13 — Reports and readiness

**Verified** — the 13 required reports exist in the project root, all commands and outputs above are reproducible, and the production database was never modified. Final status: **C**.

| Stage | Implemented | Tested | Verified | Notes |
| --- | --- | --- | --- | --- |
| 1 Discovery | Yes | Yes | Yes | 65 paths, 19 routers |
| 2 Environment | Yes | Yes | Yes | Redis missing; deps drift |
| 3 Database safety | Yes | Yes | Yes | 002 applied to test DB only |
| 4 Backend runtime | Yes | Yes | Yes | health/ready 200 |
| 5 Auth/RBAC/tenancy | Yes | Yes | Yes | 2-tenant live pass; logout fixed |
| 6 Business CRUD | Yes | Yes | Yes | payment status inconsistency |
| 7 Documents | Yes | Yes | Yes | `file_path` exposure |
| 8 RAG | Yes | Yes | Partial | hash fallback only |
| 9 MCP | Yes | Yes | Yes | 30 tools; RBAC/tenant enforced |
| 10 Security | Yes | Yes | Yes | 42/44 probes clean |
| 11 Performance | Yes | Yes | Partial | smoke only, single worker |
| 12 Frontend | Yes | Yes | Yes | session restore cross-site issue |
| 13 Reports | Yes | Yes | Yes | 13 reports delivered |
