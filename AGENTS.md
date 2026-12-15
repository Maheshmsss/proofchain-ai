# Agent instructions

## Project

ProofChain AI is a FastAPI backend with a vanilla HTML/CSS/JavaScript frontend. The backend models customers, invoices, purchase orders, deliveries, payments, uploaded evidence, audit history, document extraction, and reconciliation. The frontend is served separately and calls the backend over HTTP.

## Working in this repository

- Read the relevant route, Pydantic schema, SQLAlchemy model, service, and related document-processing/reconciliation code before changing a business flow. Keep API behavior, persistence, validation, audit history, and frontend usage consistent.
- Backend code lives under `backend/app/`; route handlers are in `backend/app/api/routes/`, SQLAlchemy models in `backend/app/models/`, schemas in `backend/app/schemas/`, and business logic in `backend/app/services/`, `backend/app/document_processing/`, and `backend/app/reconciliation/`.
- Use the existing SQLAlchemy `Base` from `backend.app.database.session` for models. When adding a model, also register it in `backend/app/database/base.py` so table creation can discover it. Treat schema changes as database changes; check the repository's table/setup scripts and document any required migration or manual database step.
- API handlers use FastAPI dependency injection for database sessions (`get_db`), Pydantic request/response schemas, and SQLAlchemy ORM queries. Preserve existing endpoint paths and response contracts unless the task explicitly calls for an API change.
- Keep audit events in the same transaction as the business write where the existing flow audits changes. Follow the established `create_audit_log` pattern for create, update, and delete operations that affect audited business records.
- Document ingestion supports PDF, image, CSV, and Excel paths. Keep extraction, validation, dispatch, and persistence responsibilities aligned with the existing document-processing pipeline; do not treat extracted data as verified without the relevant validation/reconciliation step.
- The frontend is plain JavaScript modules under `frontend/js/`, with shared API configuration in `frontend/js/config.js` and request helpers in `frontend/js/services/api.js`. Avoid adding a framework or build system unless requested. Display API errors honestly; do not invent business figures or present placeholder pages as implemented functionality.
- Follow the style of nearby code and avoid unrelated cleanup. Do not commit generated uploads, local database artifacts, virtual environments, or test fixtures unless the task specifically requires them.

## Running and validation

- Start the backend from the repository root with `python -m uvicorn backend.main:app --reload`.
- Serve the static frontend from `frontend/` with `python -m http.server 5500`; the default API URL is `http://127.0.0.1:8000` and CORS must allow the frontend origin.
- The database setup is SQL Server via `pyodbc` and Windows authentication, configured in `backend/app/database/session.py`. Database-dependent execution requires a reachable local SQL Server and the configured ODBC driver.
- There is no evident root dependency manifest or configured automated test runner. The `scripts/test_*.py` files are standalone/manual checks, not a single established test suite. Inspect the relevant script before running it; some require local services, data, or files. Do not claim tests passed unless they were actually run.
