# Architecture (current state)

ProofChain AI is a single FastAPI process (`backend/main.py`) serving REST routers backed by SQLAlchemy models and a SQL Server database. Uploaded documents are stored on the local filesystem and represented by the `Evidence` model. Extraction utilities process PDF, image, CSV, and Excel files; reconciliation and evidence-graph services operate over extracted data and relational records. A separate static frontend under `frontend/` uses ES modules and `fetch` against the API.

Authentication provides organization, user, membership models plus register/login/refresh/current-user routes. Business routers now apply authenticated organization filters and centralized RBAC; legacy rows with NULL organization ownership require reviewed mapping before live SQL Server enforcement can be verified. There is no background worker, vector store, RAG workflow, LangGraph graph, MCP server, or production observability pipeline. See [PROJECT_AUDIT.md](./PROJECT_AUDIT.md) for the verified inventory and status classification.

Login requires an explicit organization selection when a user has multiple memberships; tokens are issued only for the selected membership.

## Runtime boundaries

- **API:** `backend/main.py` and `backend/app/api/routes/`
- **Persistence:** SQLAlchemy models in `backend/app/models/`; engine/session factory in `backend/app/database/session.py`
- **Business logic:** `backend/app/services/`, `backend/app/document_processing/`, `backend/app/reconciliation/`
- **Storage:** configurable `PROOFCHAIN_UPLOAD_DIR`, defaulting to `backend/app/uploads/`
- **UI:** `frontend/index.html`, `frontend/js/`, `frontend/css/`
## Phase 4 security boundary status

Business routers use authenticated JWT dependencies, organization-scoped queries, and centralized `require_business_role` policy. New tenant-owned writes derive organization identity from the authenticated membership; legacy nullable ownership remains pending a reviewed SQL Server migration. The read-only SQL diagnostic is `scripts/diagnose_sqlserver.py`.

Document access additionally resolves paths under the configured upload root and validates common file signatures at upload time. Document extraction uses the same tenant ownership boundary as other document operations.
