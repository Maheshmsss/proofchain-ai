# ProofChain AI

AI-powered payment recovery and evidence intelligence platform built with FastAPI, SQLAlchemy, Microsoft SQL Server, and vanilla HTML/CSS/JavaScript.

## Key Capabilities

- **Multi-Tenant Security (Phase 4 & 4.1):** Argon2id authentication, HS256 JWT with Redis-backed `jti` revocation and refresh-token rotation, `HttpOnly` refresh cookies, RBAC (`owner`, `admin`, `analyst`, `viewer`), rate limiting, and strict organization-level data isolation.
- **Core Records & Reconciliation:** Customers, purchase orders, invoices, deliveries, payments, audit logging, missing-proof detection, and delivery-challan reconciliation.
- **Evidence Intelligence & AI (Phase 5):**
  - Multi-format document ingestion (PDF, PNG, JPG/JPEG, TIF/TIFF, DOCX, XLSX, CSV, TXT) with SHA-256 deduplication and security validation.
  - Page-preserving text extraction and Tesseract OCR fallback.
  - Pydantic-validated structured extraction (deterministic + optional Groq LLM) with human review.
  - Evidence relationship intelligence with confidence signals and approval-only confirmation.
  - Tenant-isolated RAG evidence search with Sentence Transformers (384-d) / vector store and citations.
  - Grounded AI summaries, deterministic anomaly detection, and an admin-only AI evaluation framework.

## Documentation

- [PHASE_5_IMPLEMENTATION_PLAN.md](./PHASE_5_IMPLEMENTATION_PLAN.md)
- [PHASE_5_AI_ARCHITECTURE.md](./PHASE_5_AI_ARCHITECTURE.md)
- [PHASE_5_API_DOCUMENTATION.md](./PHASE_5_API_DOCUMENTATION.md)
- [PHASE_5_DATABASE_CHANGES.md](./PHASE_5_DATABASE_CHANGES.md)
- [PHASE_5_DEPLOYMENT_GUIDE.md](./PHASE_5_DEPLOYMENT_GUIDE.md)
- [PHASE_5_KNOWN_LIMITATIONS.md](./PHASE_5_KNOWN_LIMITATIONS.md)
- [DATABASE_MIGRATION_PLAN.md](./DATABASE_MIGRATION_PLAN.md)
