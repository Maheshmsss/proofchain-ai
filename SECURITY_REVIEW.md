# Security review (initial)

## Verified risks

- Live SQL Server tenant isolation remains unverified because ODBC Driver 18 cannot negotiate encryption/credentials; synthetic SQLite tests cover cross-organization reads, writes, downloads, graph access, and summaries.
- Development CORS origins and wildcard methods/headers remain configured.
- Uploads validate extension and size but not content signatures, malware, or tenant ownership.
- File download/preview routes are organization-scoped through authenticated dependencies; legacy rows with NULL ownership remain inaccessible until reviewed migration.
- SQL Server settings are now environment-driven, but secrets and deployment secret management are not implemented.
- AI/RAG prompt-injection and retrieval data-leakage controls are not implemented because those integrations are not present.

## Current mitigations

- Upload filenames are reduced to a basename and stored under UUID-generated names.
- Upload extension allowlist and 10 MB limit are enforced.
- Core app import no longer eagerly loads optional database/extraction dependencies.
- Database-backed readiness is exposed separately from liveness.
- Authentication uses Argon2id and HS256 JWT with environment secrets. Business routers require authenticated users and centralized RBAC (`require_business_role`); new writes derive organization ownership from the token.
- Successful and invalid-password login attempts are recorded as metadata-only audit events; passwords and tokens are not logged.

Legacy ownership migration, live SQL Server verification, secure production upload scanning, rate limiting, and production secret management remain release blockers. No ambiguous migration was executed.

### Final verification additions

- Document extraction is organization-filtered like download and preview.
- File reads reject paths outside the resolved configured upload root.
- Uploads validate content signatures for supported binary types and UTF-8 validity for CSV.
- Synthetic tests cover anonymous access, RBAC restrictions, forged organization fields, cross-tenant object IDs, document operations, evidence relationships, reports, investigations, and audit logs.
- Registration, successful login, and failed login attempts now emit metadata-only audit events; unknown-user failures are recorded without assigning an organization.
- Login no longer selects the first membership for multi-organization users; an explicit organization ID is required and validated against the user's memberships.
