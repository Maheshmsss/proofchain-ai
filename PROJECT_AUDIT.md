# ProofChain AI Project Audit

**Audit date:** 2026-12-11  
**Scope:** Repository inspection, read-only API smoke checks, and frontend integration against existing API contracts. No database writes or production actions were performed.

## Executive summary

ProofChain AI contains a FastAPI/SQLAlchemy backend, a static vanilla JavaScript frontend, SQL Server connection code, CRUD routes for core records, document upload/extraction utilities, evidence-graph routes, basic reconciliation, missing-proof detection, and manual scripts. The frontend now calls existing CRUD, document, investigation, report, audit, and health APIs. Core UI operations are integrated, but detail/history workflows, server-side search/pagination, graph relationship review controls, and requested exports remain incomplete. The project is not deployment-ready: SQL Server cannot be verified here, authentication/authorization are absent, and AI/RAG/LangGraph/MCP and deployment infrastructure are not implemented.

## Baseline checks

| Check | Result | Evidence |
|---|---|---|
| `python -m compileall -q backend scripts` | **PASS** | All Python files compiled successfully. |
| `from backend.main import app` | **PASS** | Import now succeeds after lazy SQL Server engine creation and lazy document-extractor imports. |
| FastAPI `TestClient` smoke checks (`/`, `/health`, `/ready`) | **PASS** | `/` and `/health` return 200. `/ready` is 503 under system Python without pyodbc and 200 under the repository venv. |
| Git status/history | **NOT AVAILABLE** | No `.git` directory exists at the repository root. |
| `node --check` frontend modules | **PASS** | `app.js`, `data-pages.js`, `overview.js`, `services/api.js`, and `evidence-graph.js` passed after the integration changes. |
| SQL Server connectivity | **PASS (project venv, outside sandbox)** | Connected to `ProofChainAI`; Engine/Session `SELECT 1`, isolated temp-table commit/rollback, and `/ready` passed. Transport was Shared memory. See `DEPLOYMENT_READINESS.md`. |
| Automated test suite | **PARTIAL** | Two SQLite API tests and five SQL Server CRUD/session integration tests pass; broader endpoint/business-flow coverage remains incomplete. |

## Functionality inventory

### Backend API

| Area | Current implementation | Status |
|---|---|---|
| FastAPI application and CORS | `backend/main.py` registers routers, configured development CORS, liveness, DB readiness, and auth routes | **PARTIALLY COMPLETE** — business-route protection and production CORS policy are not complete |
| Customers | CRUD routes and integrated frontend create/read/update/delete/local search | **PARTIALLY COMPLETE** — no server pagination/filtering, customer history/detail panels, ownership, or automated API tests |
| Invoices | CRUD routes and integrated frontend; optional PO association accepted and checked | **PARTIALLY COMPLETE** — no payment balance/status calculation or pagination |
| Payments | CRUD routes and integrated frontend; payment rows belong to one invoice | **PARTIALLY COMPLETE** — no allocation model, overpayment policy, balance API, or payment history panel |
| Purchase orders | CRUD routes under `/purchase-orders`; customer validation and audit logging | **PARTIALLY COMPLETE** — no matching endpoint, discrepancy endpoint, search, or pagination |
| Deliveries | CRUD routes under `/deliveries`; customer/PO consistency checks and audit logging | **PARTIALLY COMPLETE** — no delivery-challan record model linkage, search, pagination, or automated tests |
| Documents/evidence | Upload, list, detail, download, preview, extraction routes; frontend upload/list/preview/download/extract | **PARTIALLY COMPLETE** — no content-signature scan, delete, extraction status/error model, auth, or malware strategy |
| Evidence graph | Relationship creation, listing, verification, history, connections, validation, suggestions, search, visualization under `/evidence-graph` | **PARTIALLY COMPLETE** — human status transition exists, but authorization/audit consistency and complete frontend review workflows are missing |
| Investigations | Invoice payment summary under `/investigations`; frontend list/detail data view | **PARTIALLY COMPLETE** — no investigation persistence, evidence analysis, workflow history, or AI recommendations |
| Reports | Financial summary under `/reports/summary`; frontend summary view | **PARTIALLY COMPLETE** — summary now includes customer count, invoice/payment totals, outstanding and overdue invoice count; no PDF/Excel export |
| Audit logs | List/entity/history routes; frontend log listing | **PARTIALLY COMPLETE** — no authorization/append-only enforcement beyond convention; date/entity filters not integrated |
| Reconciliation | Delivery-challan route under `/reconciliation`; reusable invoice/PO and delivery/PO functions | **PARTIALLY COMPLETE** — limited fields and discrepancy schema; invoice route is not exposed |
| Missing proof | Required/conditional/optional category detector and PO route under `/missing-proof` | **PARTIALLY COMPLETE** — category presence is not a full conditional business-rule engine and does not persist investigation evidence status |
| Health/settings | `/health` and DB-backed `/ready`; settings frontend displays status without secrets | **PARTIALLY COMPLETE** — no AI/storage configuration diagnostics or production readiness checks |

### Existing API endpoints

- `/` GET
- `/health` GET; `/ready` GET
- `/customers/` POST, GET; `/customers/{customer_id}` GET, PUT, DELETE
- `/invoices/` POST, GET; `/invoices/{invoice_id}` GET, PUT, DELETE
- `/payments/` POST, GET; `/payments/{payment_id}` GET, PUT, DELETE
- `/purchase-orders/` POST, GET; `/purchase-orders/{po_id}` GET, PUT, DELETE
- `/deliveries/` POST, GET; `/deliveries/{delivery_id}` GET, PUT, DELETE
- `/documents/upload` POST; `/documents/` GET; `/documents/{document_id}` GET; `/documents/{document_id}/download` GET; `/documents/{document_id}/preview` GET; `/documents/{document_id}/extract` POST
- `/evidence-graph/relationships` POST, GET; `/evidence-graph/relationships/{relationship_id}/verify` PATCH; `/evidence-graph/relationships/{relationship_id}/history` GET; `/evidence-graph/evidence/{evidence_id}/connections` GET; `/evidence-graph/relationships/{relationship_id}/validate` GET; `/evidence-graph/suggestions` GET; `/evidence-graph/relationships/search` GET; `/evidence-graph/visualization` GET
- `/investigations/` GET; `/investigations/{invoice_id}` GET
- `/reports/summary` GET
- `/audit-logs/` GET; `/audit-logs/entity/{entity_type}` GET; `/audit-logs/{entity_type}/{entity_id}` GET
- `/reconciliation/delivery-challan/{purchase_order_id}` GET
- `/missing-proof/{purchase_order_id}` GET

## Database models and tables

SQLAlchemy models are registered in `backend/app/database/base.py` and use SQL Server through `mssql+pyodbc` in `backend/app/database/session.py`.

| Model/table | Important fields/constraints | Status |
|---|---|---|
| `Customer` / `customers` | company name required; contact fields optional | **PARTIALLY COMPLETE** |
| `Invoice` / `invoices` | unique invoice number; customer/optional PO FK; `Numeric(12,2)` amount; dates/status | **PARTIALLY COMPLETE** — API now accepts/validates optional PO association; no relationships or balance column/service |
| `PurchaseOrder` / `purchase_orders` | unique PO number; customer FK; amount and quantity | **PARTIALLY COMPLETE** |
| `Delivery` / `deliveries` | unique delivery number; customer/PO FK; date/quantity/status | **PARTIALLY COMPLETE** |
| `Payment` / `payments` | unique reference; invoice FK; `Numeric(12,2)` amount; date/status | **PARTIALLY COMPLETE** |
| `Evidence` / `evidence` | optional invoice/PO FKs; file path, category, extracted text/data | **PARTIALLY COMPLETE** — no processing state, hash, size, MIME/signature, or source-location fields |
| `EvidenceRelationship` / `evidence_relationships` | FKs, allowed-range DB check for confidence, status, explanation, uniqueness | **PARTIALLY COMPLETE** — no reviewer/actor field or transition history table |
| `AuditLog` / `audit_logs` | actor/action/entity and JSON text snapshots | **PARTIALLY COMPLETE** — no immutable database policy or indexes for common filters |

Financial calculations use `Decimal` in investigation/reconciliation code, but report serialization converts totals to `float`, which is unsuitable for exact monetary APIs.

## Frontend inventory

The static app is in `frontend/` and uses ES modules, a centralized client in `frontend/js/services/api.js`, and existing Chart.js/Cytoscape CDN references.

| Page | Current state |
|---|---|
| Overview | **PARTIALLY COMPLETE** — actual customer/invoice/amount/payment/outstanding/overdue KPIs, exposure chart, evidence review counts, recent invoices and invoice-level investigations; no customer/payment history drill-down |
| Evidence Graph | **PARTIALLY COMPLETE** — visualization, status filter, Cytoscape styling, and review guidance; no relationship create/verify/reject/history UI |
| Customers, Invoices, Payments, Purchase Orders, Deliveries | **PARTIALLY COMPLETE** — API-backed CRUD and local search; associations use numeric IDs, no server pagination/filtering or detail/history pages |
| Documents & Evidence | **PARTIALLY COMPLETE** — upload with category and record association, list, preview/download, extraction action; no delete, processing state, or progress UI |
| Investigations | **PARTIALLY COMPLETE** — displays invoice-level payment/outstanding results; not persisted investigations or evidence analysis |
| Reports | **PARTIALLY COMPLETE** — backend summary only; exports and other report types absent |
| Audit Logs | **PARTIALLY COMPLETE** — displays log rows; date/entity filters and activity detail absent |
| Settings | **PARTIALLY COMPLETE** — liveness/readiness status; no editable settings or provider/storage diagnostics |

## AI, RAG, LangGraph, MCP, observability, evaluation

The dependency environment contains packages such as Groq, LangChain, LangGraph, FastMCP, Sentence Transformers, LangSmith, Ragas, and DeepEval, but repository source inspection found no implemented production modules for these integrations. The corresponding package directories contain only `__init__.py` placeholders or are absent.

- AI analysis/RAG: **MISSING**
- LangGraph workflows/checkpointing/human approval: **MISSING**
- FastMCP tools/server: **MISSING**
- LangSmith observability: **MISSING**
- Ragas/DeepEval evaluation dataset and runner: **MISSING**

## Missing or broken integrations

1. System Python lacks `pyodbc`; the repository venv has pyodbc, but the current read-only SQL Server inspection fails with ODBC Driver 18 encryption/credential negotiation before schema access.
2. A minimal pinned dependency manifest exists; authentication dependencies are declared but unavailable under the venv's `PIP_NO_INDEX=1` policy, and broader AI/testing/production dependencies are not locked.
3. No Dockerfile, Compose file, CI workflow, environment template, or migration system is present.
4. Frontend CRUD operations are wired, but local-only search, missing detail/history flows, and graph review controls remain incomplete.
5. SQL Server settings are environment-driven, but the default uses local Windows authentication and has not been verified here.
6. Authentication foundation and business-router authentication/tenant filters now exist; centralized role enforcement is applied. Legacy SQL Server ownership remains nullable pending reviewed migration, and rate limiting is not implemented. See [API_PROTECTION_MATRIX.md](./API_PROTECTION_MATRIX.md).
7. Liveness/readiness routes exist, but there is no production structured logging or complete readiness coverage.

## Security concerns

- Local SQL Server defaults and Windows-auth mode are development defaults; production secret/authentication setup is not established.
- Wildcard HTTP methods/headers and development localhost origins in CORS configuration.
- File upload validates extension and size but not MIME/signature, malware, decompression hazards, or tenant authorization.
- Download/preview endpoints expose files to any caller because authentication is absent.
- File paths are stored as absolute paths and are not validated against an allowed storage root when serving.
- Legacy SQL Server rows cannot yet be assigned to organizations because ODBC Driver 18 encryption/credential negotiation blocks read-only inspection. CSRF strategy, rate limiting, and production secret management remain open. Synthetic authentication and tenant-isolation tests pass; live SQL Server isolation is unverified.
- AI/RAG/MCP prompt-injection and data-leakage controls are not implemented.
- Error responses may include raw extraction exception text.

## Testing gaps

- `backend/tests` contains two SQLite API tests and five SQL Server customer/invoice/payment/PO CRUD plus transaction tests; broad upload, extraction, reconciliation, security, and browser coverage is missing.
- `scripts/test_*.py` are manual scripts with mixed database/file/service prerequisites.
- No frontend unit, integration, browser, accessibility, or security tests.
- No isolated test database configuration or synthetic end-to-end fixture suite.
- No CI test workflow.

## Dependency and compatibility concerns

- System Python and project venv are Python 3.14.0; the project has no declared supported Python range.
- Project venv contains FastAPI 0.165.2, SQLAlchemy 2.1.10, Pydantic 2.14.4, Uvicorn 0.56.0 and pyodbc 5.5.0. Installed ODBC Drivers are 17.10.6.1 and 18.5.2.1. `requirements.txt` pins different versions (including pyodbc 5.3.0); clean-environment compatibility remains unverified.
- Installed packages are global/environment state rather than a reproducible project lock.
- FastAPI/SQLAlchemy/Pydantic versions are modern but unpinned relative to this codebase; compatibility must be verified after a manifest is created.

## Recommended implementation sequence

1. Establish reproducible configuration and dependencies; add `.env.example`, health/readiness, structured errors, and a safe SQL Server startup strategy.
2. Add pytest fixtures with an isolated test database strategy and API contract tests without touching user data.
3. Harden models/services and financial calculations (Decimal, payment allocation, integrity, pagination/filtering, audit guarantees).
4. Harden document upload/storage and complete extraction metadata/status/error handling.
5. Complete reconciliation and missing-proof result schemas with expected/actual/difference/source/severity/next action.
6. Implement evidence relationship review/audit semantics and integrate the graph UI.
7. Integrate all existing frontend pages with supported API operations, empty/loading/error states, and no visual redesign.
8. Implement authentication/authorization and tenant/ownership boundaries before production use.
9. Add AI/RAG/LangGraph/MCP integrations behind explicit human-review boundaries, with grounded citations and observability.
10. Add report exports, evaluation, Docker/CI/deployment documentation, and run the full verification matrix.

## Release assessment

### Final Phase 4 security verification

Source review found and fixed a document extraction tenant-filter bypass and strengthened file access controls with upload-root containment and content signatures. Expanded security tests pass, but live SQL Server schema/ownership inspection remains unavailable due ODBC 08001 SSPI/encryption negotiation. The API protection matrix reconciles all 39 OpenAPI paths.

Multi-organization login was also corrected: the API now requires an explicit organization selection rather than choosing the first membership.

**NOT READY FOR DEPLOYMENT.** Authentication/authorization and tenant isolation, incomplete frontend workflows, incomplete automated coverage, missing AI/infrastructure integrations, and lack of a dedicated CI SQL Server test database are release blockers. Local SQL Server connectivity and rollback-isolated CRUD tests pass in the project venv. No feature is marked complete solely because a source file exists.
