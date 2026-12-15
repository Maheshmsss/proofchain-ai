# Development Progress

**Last updated:** 2026-12-11

## Current phase

### Phase 1 — Repository audit

- [x] Inspected repository structure and source files.
- [x] Inspected FastAPI entry point, routers, models, schemas, services, document processing, reconciliation, frontend, scripts, data, and storage directories.
- [x] Recorded existing endpoints, tables, pages, integrations, security risks, and testing gaps in [PROJECT_AUDIT.md](./PROJECT_AUDIT.md).
- [x] Ran safe Python compilation check: `python -m compileall -q backend scripts` — **PASS**.
- [x] Checked Git metadata — **NO `.git` DIRECTORY FOUND**.
- [x] Imported FastAPI app after lazy dependency hardening — **PASS** (19 routes registered).
- [x] Smoke-tested `/` and `/health` with FastAPI `TestClient` — **PASS**.
- [x] `/ready` smoke tested: system Python returns **503** without pyodbc; project venv returns **200** with SQL Server available.
- [x] Verify SQL Server/ODBC using Engine and Session SELECT, temp-table commit/rollback, direct DB name/transport query, and `/ready`; local project-venv connectivity passed.
- [x] Add a minimal pinned runtime dependency manifest and environment configuration; broader AI/test/deployment dependencies and a lockfile remain outstanding.

## Implementation status

| Workstream | Status | Next action |
|---|---|---|
| Backend CRUD | Partially complete | Add contract tests, pagination/filtering, stronger integrity and financial rules |
| Frontend integration | Partially complete | Complete history/detail workflows, graph review controls, report exports and API-supported filters |
| Documents/OCR | Partially complete | Add safe content validation, metadata/status/error handling, and tests |
| Reconciliation/missing proof | Partially complete | Expand discrepancy/result contracts and expose missing flows |
| Evidence graph | Partially complete | Complete review UI and audit/authorization semantics |
| Authentication/authorization | Partially complete | Run dedicated live SQL Server role/tenant tests after connection is repaired; approve legacy ownership mapping |
| AI/RAG/LangGraph/MCP | Missing in repository source | Implement only after core data/security contracts are stable |
| Reports/exports | Summary only | Implement real PDF/Excel exports and verification |
| Testing/CI | Partial | Run opt-in SQL Server CRUD tests using a dedicated test DB; expand API/browser coverage and add CI |
| Deployment readiness | Missing | Add config, Docker, migrations/backup plan, logging, and readiness docs |

### Current implementation pass

- [x] Integrated customer, invoice, payment, purchase order, and delivery CRUD pages with existing APIs; added local search, edit forms, delete actions, and empty/error states.
- [x] Integrated document upload/list/preview/download/extraction, invoice-based investigation results, financial summary, audit-log listing, and read-only health/readiness settings.
- [x] Expanded financial summary with invoice-linked payment totals, per-invoice outstanding balances (floored at zero), customer count, and overdue invoice count.
- [x] Expanded overview with real summary KPIs, exposure chart, evidence relationship review counts, recent invoices, and top outstanding invoice investigations.
- [x] Preserved the existing vanilla JS/CSS structure and visual theme.
- [ ] Add association pickers, customer invoice/payment history, graph relationship create/verify/reject/history controls, server filtering/pagination, document processing metadata, and report exports.
- [x] Added organization, user, membership models and register/login/refresh/current-user endpoints using Argon2id/PyJWT; authentication runtime tests pass (5).
- [x] Applied authenticated organization filters to business routes, centralized role policy, and synthetic two-organization isolation tests (2) pass.
- [ ] Execute SQL Server ownership inspection/migration only after ODBC connectivity is repaired and an explicit reviewed mapping is approved; complete dedicated live role/tenant tests.
- [x] Python compilation, frontend syntax checks, SQLite tests, project-venv SQL readiness, and the full suite passed. Final full run: **7 passed** (2 SQLite/API + 5 SQL Server tests under outer-transaction rollback). See [TESTING_REPORT.md](./TESTING_REPORT.md).
- [x] Added five opt-in SQL Server integration tests for customer, invoice, payment, and purchase order CRUD plus session/commit/rollback. They support a dedicated test DB or explicitly enabled outer-transaction rollback mode on the current DB; they do not create/drop schema.
- [x] Added an idempotent schema preparation script that creates only missing tables in a guarded test database.
- [x] Ran all five SQL Server CRUD/session tests against the current DB under an explicit outer transaction; all passed and the transaction rolled back after each test. A dedicated test DB is still recommended for CI.

## Blockers

1. System Python lacks `pyodbc`; repository venv has pyodbc 5.5.0 and ODBC Drivers 17/18; use the venv when running the app.
2. Local SQL Server and `/ready` pass under the repository venv; TCP/IP is disabled and local transport is Shared memory. Dedicated CI test DB is not configured; local integration tests require explicit rollback-only opt-in.
3. A minimal pinned `requirements.txt` exists, but no Git history or lockfile exists and AI dependencies are not represented there.
4. Authentication source is present, but the active project venv has `PIP_NO_INDEX=1` and lacks `argon2-cffi`/`PyJWT`; auth calls cannot complete until those dependencies are installed and `PROOFCHAIN_JWT_SECRET` is configured.
5. SQL Server metadata inspection is blocked by ODBC Driver 18 encryption/credential negotiation, so ownership counts and mapping cannot be inferred.
6. Direct auth probes correctly fail closed with explicit missing `argon2-cffi`/`PyJWT` RuntimeErrors; no authentication test is marked passed.
4. Authentication source is present, but the active project venv lacks `argon2-cffi` and `PyJWT`; auth calls cannot complete until those dependencies are installed and `PROOFCHAIN_JWT_SECRET` is configured.

## Change log

### Phase 4 current verification note

Authentication dependencies are installed (`argon2-cffi==23.1.0`, `PyJWT==2.10.1`) and six authentication/RBAC tests pass. Two synthetic tenant-isolation tests pass. The latest full run is **10 passed, 5 skipped**. The old blocker entries above are historical; the remaining blocker is SQL Server ODBC encryption/credential negotiation, which prevents ownership counts and live tenant tests. No ownership migration has been executed.

The dedicated SQL Server test attempt used `PROOFCHAIN_TEST_DB_NAME=ProofChainAI_Test` and failed with **5 fixture-setup errors** at the same ODBC 08001 encryption/SSPI negotiation error. Rollback mode was not enabled because its implementation targets the existing `ProofChainAI` database.

Final security verification added organization filtering to document extraction, upload signature validation, upload-root path containment, and expanded RBAC/tenant/file security tests. Latest targeted tests: **13 passed**; latest full suite: **13 passed, 5 skipped**. SQL Server and legacy ownership remain blocked.

The final auth audit-log change was validated with **11 focused auth/tenant tests** and a full rerun of **13 passed, 5 skipped**.

Multi-organization login selection was then hardened and validated with **8 authentication tests**; ambiguous login returns 409 and explicit valid organization selection succeeds. Final full suite: **14 passed, 5 skipped**.

- 2026-12-11: Completed initial audit and baseline checks; created `PROJECT_AUDIT.md` and this progress tracker. No database data was changed.
- 2026-12-11: Added environment-driven database/storage configuration, lazy SQL Server engine creation, liveness/readiness endpoints, optional extraction imports, `.env.example`, `.gitignore`, and a production dependency manifest. Core app import and health smoke checks now pass.
- 2026-12-11: Added invoice-to-purchase-order request/response association validation while preserving customer ownership checks; Python and frontend syntax checks remain clean.
- 2026-12-11: Connected existing CRUD and utility APIs to frontend pages and improved dashboard/report summary calculations. No database or production data was modified.
- 2026-12-11: Added isolated SQLite pytest coverage for customer create/list and payment-linked financial summary; `2 passed`.
- 2026-12-11: Verified local SQL Server connectivity, ORM session, SELECT, temp-table commit/rollback, and `/ready` from the project venv. Added guarded opt-in SQL Server integration coverage; five tests skip until a dedicated test database is configured.
- 2026-12-11: Ran all five SQL Server CRUD/session tests against `ProofChainAI` with `PROOFCHAIN_RUN_SQLSERVER_ROLLBACK_TESTS=yes`; **5 passed** inside rolled-back outer transactions. Full suite: **7 passed**. No persistent business rows or schema changes were made.
- 2026-12-11: Continued Phase 4 audit. Dependency installation was blocked by `PIP_NO_INDEX=1`; SQL Server ownership inspection was blocked before schema access by ODBC Driver 18 negotiation. Added [API_PROTECTION_MATRIX.md](./API_PROTECTION_MATRIX.md) and a non-destructive legacy ownership migration plan; no database changes were made.
- 2026-12-11: Installed `argon2-cffi==23.1.0` and `PyJWT==2.10.1`. Authentication tests: **5 passed**; synthetic tenant isolation: **2 passed**; full suite: **9 passed, 5 skipped**. Added centralized backend RBAC policy and updated route matrix. SQL Server ownership inspection remains blocked; no migration executed.
