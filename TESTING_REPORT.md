# Testing report

## Executed checks

### Dedicated SQL Server integration attempt (2026-12-11)

- Environment used: `PROOFCHAIN_TEST_DB_NAME=ProofChainAI_Test`, `PROOFCHAIN_TEST_DB_SERVER=localhost`, `PROOFCHAIN_TEST_DB_DRIVER=ODBC Driver 18 for SQL Server`, `PROOFCHAIN_TEST_DB_TRUSTED_CONNECTION=true`; rollback-mode variable was unset.
- Command: `venv\Scripts\python.exe -m pytest backend/tests/test_sqlserver_crud.py -q -p no:cacheprovider`.
- Result: **5 errors during fixture setup**, not passes. Every test failed before schema inspection at `engine.connect()` with ODBC 08001 encryption/SSPI negotiation failure. No test database or application records were modified.

### Final security verification (2026-12-11)

- Fixed document extraction tenant filtering.
- Added upload-root path containment and content-signature validation for supported binary types plus UTF-8 CSV validation.
- Added coverage for anonymous access, viewer/analyst RBAC, forged organization fields, cross-tenant IDs, document download/preview/extraction, invalid signatures, and sanitized filenames.
- Targeted security/API tests: **12 passed**.
- Latest full pytest suite: **12 passed, 5 skipped**.
- Python compilation: **PASS**.
- Frontend `node --check` for all JavaScript files: **PASS**.
- FastAPI OpenAPI validation: **PASS**, 39 paths and 20 registered router entries.

**Latest correction:** after adding the direct stored-path traversal test, the targeted security/API run is **13 passed** and the latest full suite is **13 passed, 5 skipped**. Earlier 12-pass counts are intermediate results.

After the final authentication audit-log changes, the focused auth/tenant run was **11 passed**, and the rerun full suite remained **13 passed, 5 skipped**.

After fixing multi-organization login selection, `backend/tests/test_auth.py` was rerun: **8 passed**. Ambiguous login returns 409 without an explicit organization and succeeds with a valid organization ID. The final full suite then returned **14 passed, 5 skipped**.
- The test fixture confirms rollback mode would select `config.DATABASE_NAME` (`ProofChainAI`) and is therefore intentionally not used.

### Phase 4 execution (2026-12-11)

- `venv\Scripts\python.exe -m pytest -q backend/tests/test_core_api.py backend/tests/test_auth.py backend/tests/test_tenant_isolation.py -p no:cacheprovider` — **9 passed** (2 core, 5 authentication, 2 synthetic tenant-isolation).
- `venv\Scripts\python.exe -m pytest -q -rs backend/tests -p no:cacheprovider` — **9 passed, 5 skipped**. All five skips are the SQL Server CRUD/session tests in `test_sqlserver_crud.py`; each requires `PROOFCHAIN_TEST_DB_NAME` or explicit rollback mode.
- Centralized `require_business_role` policy is applied to business routers: authenticated reads, analyst/admin/owner writes, and owner/admin destructive or relationship-verification operations.

- `python -m compileall -q backend scripts` — **PASS**.
- `from backend.main import app` — **PASS**, 19 routes registered after lazy dependency changes.
- FastAPI `TestClient`: `GET /` — **PASS (200)**.
- FastAPI `TestClient`: `GET /health` — **PASS (200)**.
- FastAPI `TestClient` using system Python: `GET /ready` — **503** because that interpreter lacks `pyodbc`. With the repository venv, `/ready` returns 200 (see SQL Server probe below).
- `node --check` for the existing frontend ES modules — **PASS**.
- `python -m compileall -q backend` after invoice association changes — **PASS**.
- `node --check` for `frontend/js/app.js`, `frontend/js/pages/data-pages.js`, and `frontend/js/services/api.js` after the initial integration pass — **PASS**.
- Final `node --check` for `app.js`, `data-pages.js`, `overview.js`, `services/api.js`, and `evidence-graph.js` — **PASS**.
- Final system-Python FastAPI smoke: `/health` **200**, `/openapi.json` **200**, 19 routes registered; `/ready` **503** because pyodbc is missing from system Python.
- Source check: readiness errors no longer return raw database-driver exception details to unauthenticated callers.
- `venv\Scripts\python.exe -m pytest backend/tests -q` — **PASS: 2 passed** using per-test in-memory SQLite. Pytest emitted a cache-path permission warning; no test failed.
- Clean rerun with `venv\Scripts\python.exe -m pytest backend/tests -q -p no:cacheprovider` — **PASS: 2 passed**, no warnings.
- SQL Server reliability probe (`venv\Scripts\python.exe scripts\check_sqlserver_reliability.py`, outside sandbox) — **PASS**: Engine Connection and ORM Session created; `SELECT 1` returned 1; connected DB was `ProofChainAI`; transport was Shared memory; temporary-table commit and rollback passed; `/ready` returned 200.
- SQL Server integration test discovery — **PASS**: five opt-in tests collected for customer/invoice/payment/PO CRUD plus session transactions. They require a separately named `PROOFCHAIN_TEST_DB_NAME`; tests never create/drop tables.
- Full pytest collection (`venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`) — **2 passed, 5 skipped**. SQL Server CRUD tests skipped because no dedicated test database is configured.
- Explicit rollback-only SQL Server integration run (`PROOFCHAIN_RUN_SQLSERVER_ROLLBACK_TESTS=yes venv\Scripts\python.exe -m pytest backend/tests/test_sqlserver_crud.py -q -p no:cacheprovider`) — **5 passed** against `ProofChainAI`. Each test used UUID-backed synthetic records inside an outer SQL transaction that was rolled back; no schema/table creation or persistent business-record writes occurred.
- Final full run with rollback-only SQL Server mode — **7 passed** (2 SQLite/API tests and 5 SQL Server tests), no skips.

## Not yet tested

Read-only SQL diagnostic: `venv\Scripts\python.exe scripts/diagnose_sqlserver.py` was executed. It reported Python 3.14.0, pyodbc 5.5.0, ODBC Drivers 17/18, Windows integrated authentication, and failed before schema inspection with ODBC 08001 encryption/SSPI credentials error. An ODBC 17 diagnostic produced the same error.

**Correction after the RBAC test was added:** the latest targeted run is **10 passed** and the latest full run is **10 passed, 5 skipped**. Earlier 9/5 counts in this report are historical intermediate runs.

SQL Server CRUD tests in CI against a dedicated test database, uploads/extraction, reconciliation, evidence-graph persistence, frontend browser behavior, and deployment. Dedicated per-role live SQL Server tests remain blocked by the current ODBC connection failure. No permanent business rows or tables were written.

## Phase 4 dependency/runtime resolution

The project venv initially had `PIP_NO_INDEX=1`, so package discovery was blocked. With the package source explicitly enabled, compatible pinned dependencies were installed successfully: `argon2-cffi==23.1.0` and `PyJWT==2.10.1`. Authentication runtime tests now execute and pass (5 tests), and synthetic tenant-isolation tests pass (2 tests). The five skipped SQL Server tests remain opt-in because they require a dedicated test database or explicit rollback mode.

```powershell
Remove-Item Env:PIP_NO_INDEX -ErrorAction SilentlyContinue
venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple argon2-cffi==23.1.0 PyJWT==2.10.1
venv\Scripts\python.exe -m pytest -q backend/tests/test_auth.py backend/tests/test_tenant_isolation.py
```

The requested SQL Server metadata inspection failed before reading schema/rows because ODBC Driver 18 reported `Encryption not supported on the client` / `No credentials are available in the security package`. No migration was run; ownership remains unresolved and Phase 4 is not complete for the live SQL Server deployment.
