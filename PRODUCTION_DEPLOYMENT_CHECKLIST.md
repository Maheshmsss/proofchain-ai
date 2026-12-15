# PRODUCTION DEPLOYMENT CHECKLIST — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Use:** work top to bottom. Do not tick a box without the stated evidence. Items marked **[BLOCKER]** must be closed before any production traffic.
- **Deployment model assumed:** one reverse proxy serving the SPA and proxying `/api` (or a separate API host) over HTTPS, a dedicated SQL Server database, and a Redis instance. Single-writer pilot may use one API worker; multi-worker requires Redis.

---

## 0. Release inputs

- [ ] Release artefact built from a **tagged commit** (currently **not a git repo** — initialise and tag first, blocker H-3).
- [ ] `requirements.lock.txt` generated from the tested venv and committed.
- [ ] Change record / risk acceptance signed for any open P1 item.
- [ ] Backup and rollback owner named.
- [ ] Maintenance window agreed (migrations 001/002).

## 1. Host and runtime

- [ ] Production Python version pinned and matches the tested runtime (3.14.0 tested).
- [ ] `python -m venv` created on the host; `pip install -r requirements.lock.txt`.
- [ ] Production extras installed: `sentence-transformers`, `faiss-cpu` (if used), `groq`, `redis`.
- [ ] `pip check` → no broken requirements.
- [ ] `pip-audit` run; no unresolved High/Critical.
- [ ] ODBC Driver 18 for SQL Server installed.
- [ ] Tesseract installed and discoverable via PATH or `TESSERACT_CMD`; version recorded.
- [ ] OS timezone/clock synced (JWT `exp`/`iat` correctness).
- [ ] Disk space for uploads + vector store + logs; backup mount configured.

## 2. Secrets and environment **[BLOCKER if skipped]**

Create `/etc/proofchain/proofchain.env` (or the platform secret store) with **at least**:

```ini
PROOFCHAIN_ENV=production
PROOFCHAIN_DB_SERVER=<prod-sql-host>
PROOFCHAIN_DB_NAME=<prod-db-name>
PROOFCHAIN_DB_DRIVER=ODBC Driver 18 for SQL Server
PROOFCHAIN_DB_TRUSTED_CONNECTION=true
PROOFCHAIN_DB_ENCRYPT=yes
PROOFCHAIN_DB_TRUST_SERVER_CERTIFICATE=false
PROOFCHAIN_DB_HOST_NAME_IN_CERT=<sql-host-fqdn>

PROOFCHAIN_ALLOWED_ORIGINS=https://app.example.com
PROOFCHAIN_FORCE_HTTPS=true
PROOFCHAIN_ENABLE_DOCS=false
PROOFCHAIN_COOKIE_SECURE=true
PROOFCHAIN_COOKIE_SAMESITE=lax          # or none only if API is on another site

PROOFCHAIN_JWT_SECRET=<>=32 chars, high entropy, unique per environment>
PROOFCHAIN_JWT_PREVIOUS_SECRETS=        # only during key rotation

PROOFCHAIN_REDIS_URL=redis://<host>:6379/0
PROOFCHAIN_REVOCATION_BACKEND=auto

PROOFCHAIN_RATE_LIMIT_ENABLED=yes
PROOFCHAIN_AUTH_RATE_LIMIT_LOGIN=10
PROOFCHAIN_AUTH_RATE_LIMIT_REGISTER=5
PROOFCHAIN_AUTH_RATE_LIMIT_REFRESH=30

PROOFCHAIN_UPLOAD_DIR=/var/lib/proofchain/uploads
PROOFCHAIN_MALWARE_SCANNER=clamav
PROOFCHAIN_CLAMAV_HOST=127.0.0.1
PROOFCHAIN_CLAMAV_PORT=3310

EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
VECTOR_STORE_TYPE=local
VECTOR_STORE_PATH=/var/lib/proofchain/vectors
GROQ_API_KEY=<secret>
GROQ_MODEL=llama-3.3-70b-versatile

MCP_AUTH_ENABLED=true
MCP_TRANSPORT=http
MCP_HOST=127.0.0.1
MCP_PORT=8001
```

- [ ] Secret file permissions `600`, owned by the service account, excluded from backups of source.
- [ ] `.env` **not** committed; only `.env.example`.
- [ ] Production startup **fails closed** for: short/placeholder JWT secret, wildcard CORS, missing Redis, `DB_ENCRYPT=false`, `TrustServerCertificate=true`, `MCP_AUTH_ENABLED=false` (all verified in this audit).
- [ ] No secrets in logs, frontend bundle, or error responses.

## 3. Database **[BLOCKER]**

- [ ] Full `COPY_ONLY` backup of production DB + log backup; restore verified on a scratch instance.
- [ ] Read-only pre-flight on production:
  - [ ] count of `organization_id IS NULL` per business table;
  - [ ] count of invalid `organization_id` references;
  - [ ] count of duplicate `invoice_number` / `delivery_number` **within** each organization;
  - [ ] confirm 11 legacy tables and version.
- [ ] Remediate any null/duplicate ownership rows.
- [ ] Apply `scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql` in the window.
- [ ] Apply `scripts/migrations/002_phase5_evidence_intelligence.sql`.
- [ ] Verify: 19 tables, `organization_id NOT NULL`, tenant-scoped unique constraints, foreign keys.
- [ ] `scripts/inspect_migration_readiness.py` against production → zero null/invalid ownership.
- [ ] Rollback scripts (`001_rollback.sql`, `002_rollback.sql`) staged and tested on the scratch restore.
- [ ] `scripts/create_tables.py` **not** used for production schema.
- [ ] Connection pool sized for worker count (`PROOFCHAIN_DB_POOL_SIZE`, `MAX_OVERFLOW`, `POOL_TIMEOUT`) below SQL Server limits.
- [ ] Least-privilege DB account for the app (no `db_owner` in steady state).

## 4. Redis **[BLOCKER]**

- [ ] Redis reachable from the API host, authenticated/TLS as required.
- [ ] `redis-cli ping` → `PONG`.
- [ ] App starts with `PROOFCHAIN_ENV=production` and `PROOFCHAIN_REDIS_URL` set.
- [ ] Cross-worker test: revoke a token on worker A, confirm `401` on worker B.
- [ ] Rate-limit test across two workers (login 429 after the configured threshold).
- [ ] Redis persistence/HA policy documented.

## 5. AI / RAG **[BLOCKER for AI features]**

- [ ] `sentence-transformers` installed; `EMBEDDING_BACKEND=sentence_transformers`.
- [ ] Embedding dimension matches `EMBEDDING_DIMENSION` (384 for all-MiniLM-L6-v2).
- [ ] `faiss-cpu` installed if `VECTOR_STORE_TYPE=faiss`; store path writable and backed up.
- [ ] `GROQ_API_KEY` set; a live extraction and RAG synthesis succeeded.
- [ ] Re-index existing documents with the real embedder.
- [ ] Run `POST /ai/evaluation/run`; store the result; confirm `embedding_model` does **not** start with `hash-fallback`.
- [ ] Prompt-injection corpus test still returns `injection_block_rate=1.0`.
- [ ] Tenant isolation test on RAG returns `grounded=false` for a foreign tenant.
- [ ] OCR preprocessing plan for degraded scans (deskew/binarize) agreed.

## 6. Reverse proxy, TLS, and frontend

- [ ] TLS certificate valid for the public host; auto-renew configured.
- [ ] HTTP → HTTPS redirect at the edge.
- [ ] SPA served from the **same site** as the API (recommended). If not, `COOKIE_SAMESITE=none` + `COOKIE_SECURE=true`.
- [ ] `PROOFCHAIN_ALLOWED_ORIGINS` contains the exact SPA origin; no `*`.
- [ ] Security headers on the SPA response:
  - [ ] `Content-Security-Policy` (no unsafe-inline beyond what the app needs)
  - [ ] `X-Content-Type-Options: nosniff`
  - [ ] `X-Frame-Options: DENY`
  - [ ] `Referrer-Policy: strict-origin-when-cross-origin`
  - [ ] `Permissions-Policy: geolocation=(), microphone=(), camera=()`
  - [ ] `Strict-Transport-Security: max-age=31536000; includeSubDomains`
- [ ] API keeps its own headers (verified) and `Cache-Control: no-store` on `/auth/*`.
- [ ] Proxy request-body limit ≥ upload limit (10 MB + overhead).
- [ ] Proxy timeouts > `DOCUMENT_PROCESSING_TIMEOUT` (120 s) and `AI_REQUEST_TIMEOUT` (30 s).
- [ ] `X-Forwarded-For`/`Forwarded` only trusted from the proxy; `PROOFCHAIN_TRUSTED_PROXY_HOSTS` set.
- [ ] `/health` and `/ready` exposed to the load balancer only (or rate-limited).
- [ ] `/docs` and `/openapi.json` disabled (`PROOFCHAIN_ENABLE_DOCS=false`).

## 7. MCP server

- [ ] `MCP_AUTH_ENABLED=true` (production refuses `false`).
- [ ] Bind to loopback or an internal network; never expose `8765` publicly without TLS + auth.
- [ ] JWT audience/issuer expected by clients documented.
- [ ] `/mcp` (no trailing slash) used by clients; `/mcp/` returns `307`.
- [ ] 30 tools discovered; viewer RBAC denied on RAG/evaluation tools.
- [ ] MCP audit rows (`MCP_TOOL_CALL`) visible in `audit_logs`.
- [ ] `docker-compose.mcp.yml` reviewed/built if used; resource limits set.

## 8. Observability and operations

- [ ] Structured logs shipped (JSON lines observed) with request id, user id, org id.
- [ ] Metrics: request rate, p50/p95/p99, 4xx/5xx, DB latency, AI latency, 429 rate, upload failures, OCR failures.
- [ ] Alerts: `/ready` failing, 5xx spike, Redis down, DB pool exhaustion, disk >80%, ClamAV down.
- [ ] Audit log retention policy and access controls.
- [ ] Dashboards for tenant isolation failures (403/404 patterns) and auth failures.
- [ ] On-call runbook links to this checklist and `KNOWN_ISSUES_AND_BLOCKERS.md`.

## 9. Pre-traffic smoke tests (run against staging, repeat in production)

- [ ] `GET /health` → `200`, `environment: production`.
- [ ] `GET /ready` → `200`, `database: available`.
- [ ] `GET /docs` → `404` (disabled).
- [ ] Register a throwaway org; login; refresh; logout; logout-all.
- [ ] Reload the SPA → session persists (same-site topology).
- [ ] Create customer → PO → invoice; post a payment; verify `/reports/summary` arithmetic.
- [ ] Upload a PDF; extract; confirm `sha256`/`page_count`; re-upload → `409`.
- [ ] Upload an `.exe`/renamed PDF/oversized file → rejected.
- [ ] Run RAG index + query; confirm citation and `grounded=true`; foreign tenant → `grounded=false`.
- [ ] Run anomaly scan and evaluation; confirm 200 and stored run.
- [ ] MCP: initialize, `tools/list` = 30, viewer denied on analyst tools.
- [ ] Confirm `file_path` is **not** present in document API responses (after M-2 fix) or accept the risk in writing.
- [ ] Confirm login 429 after threshold with `Retry-After`.
- [ ] Confirm audit rows for each mutation.

## 10. Performance and resilience

- [ ] Load test with representative data (≥10k rows/tenant) and expected concurrency.
- [ ] p95 targets agreed (suggested: read <300 ms, write <500 ms, RAG <2 s with real embeddings).
- [ ] Soak test 1–4 h: no memory growth, no connection leak.
- [ ] Failover test: Redis down → fail closed; DB down → `/ready` 503; restart recovers.
- [ ] Backup/restore drill for DB, uploads, vector store.
- [ ] Pagination enabled before large tenants onboard (H-2).

## 11. Rollback plan

- [ ] Previous application artefact retained and deployable.
- [ ] DB rollback scripts tested; data-loss implications documented.
- [ ] Feature flags for AI/RAG can be disabled without redeploy (or env toggle + restart).
- [ ] Rollback triggers defined (5xx > x%, auth failures, migration error, data corruption).
- [ ] Communication plan for rollback.

## 12. Sign-off

| Role | Name | Date | Signature |
| --- | --- | --- | --- |
| Backend lead | | | |
| Frontend lead | | | |
| DBA | | | |
| Security | | | |
| Operations | | | |
| Product owner | | | |

**Deployment is approved only when every [BLOCKER] item is checked and the P1 risk acceptances are signed. Current readiness: C — NO-GO for production until B-1…B-5 are closed.**
