# API integration status

The frontend API client is centralized in `frontend/js/services/api.js`; its base URL is `frontend/js/config.js` and defaults to `http://127.0.0.1:8000`. It supports GET, POST, PUT, PATCH, DELETE, and multipart uploads.

Customers, invoices, payments, purchase orders, and deliveries use existing collection/item CRUD routes. Search is currently over loaded records in the browser; the API has no pagination/filtering. Documents use upload/list/preview/download/extract routes. Investigations, summary reports, audit listing, and health/readiness are also connected. Evidence Graph visualization is connected, but human review controls are not yet in the UI.

The document API requires `document_category` and at least one of `invoice_id` or `purchase_order_id`; the form enforces both. Business record associations currently require numeric IDs. Missing flows include customer history, entity detail pages, relationship create/review/history, server-side pagination, audit filters, document deletion/status progress, and PDF/Excel exports. API failures are shown instead of being replaced with sample data.

The backend route inventory and current completeness classifications are maintained in [PROJECT_AUDIT.md](./PROJECT_AUDIT.md). Do not treat placeholder pages or heuristic evidence suggestions as verified business results.

Authentication and protection status are listed in [API_PROTECTION_MATRIX.md](./API_PROTECTION_MATRIX.md). Business APIs require authenticated users and apply organization filters; new writes derive organization identity from the token. Legacy SQL Server rows remain nullable until ownership is mapped and migrated safely.

Final source verification confirmed all 39 OpenAPI paths are represented in [API_PROTECTION_MATRIX.md](./API_PROTECTION_MATRIX.md). Document extraction now applies the same organization and file-root checks as download and preview.

## SQL Server integration tests

`backend/tests/test_sqlserver_crud.py` contains opt-in SQL Server CRUD and transaction checks. By default they use a separate database whose name contains `test` or `integration`, and never create/drop schema. The explicit `PROOFCHAIN_RUN_SQLSERVER_ROLLBACK_TESTS=yes` mode allows UUID-backed synthetic CRUD tests against the configured app DB inside an outer transaction rolled back after each test. That mode passed locally; use a dedicated test DB for repeatable CI. To prepare missing tables in a dedicated test DB, set `PROOFCHAIN_TEST_DB_*` and run `venv\Scripts\python.exe scripts\prepare_sqlserver_test_database.py`; it creates missing tables only and refuses the configured app DB. Then run `venv\Scripts\python.exe -m pytest -m sqlserver`.
