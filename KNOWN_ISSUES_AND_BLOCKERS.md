# KNOWN ISSUES AND BLOCKERS — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Purpose:** single source of truth for what prevents production deployment, what is merely a hardening item, and what was observed but intentionally not changed.
- **Readiness:** **C** — the application is functionally complete and security-hardened for a controlled pilot, but **not production-deployable** until the P0 blockers below are closed.
- **Nothing in this list was silently patched.** Only the logout defect was fixed (see §4).

Severity scale:

- **P0 / Blocker** — must be closed before any production traffic.
- **P1 / High** — must be closed before general availability; may be accepted for a limited pilot with written risk acceptance.
- **P2 / Medium** — fix in the first hardening sprint.
- **P3 / Low** — cosmetic or defense-in-depth.

---

## 1. P0 — Production blockers

### B-1 — Production database is not migrated

- **Evidence:** `ProofChainAI` has not had migration `001` or `002` applied. Test DB needed `002` before `/ai/anomalies/scan` stopped returning `503` and before duplicate uploads returned `409`.
- **Impact:** Phase 5 endpoints fail or degrade in production; tenant-scoped uniqueness/ownership constraints absent; duplicate uploads allowed.
- **Action:** backup → read-only ownership audit → apply `001` → apply `002` → re-run `scripts/inspect_migration_readiness.py` → smoke test.
- **Owner:** DBA + backend lead.
- **Status:** Open.

### B-2 — Redis is absent; production fails closed

- **Evidence:** no Redis service on the host; subprocess under `PROOFCHAIN_ENV=production` raises `SharedStoreUnavailableError: PROOFCHAIN_REDIS_URL must be configured for shared token revocation.`
- **Impact:** multi-worker deployments cannot revoke tokens or rate-limit consistently; production **refuses to start** without Redis (correct fail-closed behaviour, but a blocker).
- **Action:** provision Redis (or a managed equivalent), install the `redis` client, set `PROOFCHAIN_REDIS_URL`, verify cross-worker revocation and rate limiting.
- **Owner:** Platform/DevOps.
- **Status:** Open.

### B-3 — Real embedding model is not installed

- **Evidence:** `sentence-transformers` absent; RAG uses `hash-fallback:sentence-transformers/all-MiniLM-L6-v2`. `get_embedding_provider()` **raises** when `PROOFCHAIN_ENV=production` and backend is `hash`.
- **Impact:** production RAG cannot start; quality metrics were measured on a non-semantic fallback.
- **Action:** install `sentence-transformers` (and `faiss-cpu` if `VECTOR_STORE_TYPE=faiss`), set `EMBEDDING_BACKEND=sentence_transformers`, re-index, re-run evaluation.
- **Owner:** AI/backend.
- **Status:** Open.

### B-4 — Dependency manifest is not reproducible

- **Evidence:** 7 direct version drifts between `requirements.txt` and the tested venv; `pypdf`/`pandas` declared but absent; `requirements-dev.txt` lists `httpx2` but not `httpx`; no lock file; no CVE scan.
- **Impact:** a clean `pip install -r requirements.txt` may not reproduce the tested build and may pull incompatible Starlette/FastAPI combinations.
- **Action:** produce `requirements.lock.txt` from the tested venv (or install exact pins into a clean venv and re-test), add `httpx`, remove unused packages, run `pip-audit` in CI.
- **Owner:** Backend/DevOps.
- **Status:** Open.

### B-5 — SPA/API cross-site topology breaks session restore

- **Evidence:** frontend `:5500` → API `:8000` with `SameSite=lax` refresh cookie; reload drops session (`401 /auth/refresh`, login gate).
- **Impact:** users must log in after every reload in the documented dev topology; unacceptable UX and a support load.
- **Action:** serve SPA and API from one site behind a reverse proxy (preferred), or set `PROOFCHAIN_COOKIE_SAMESITE=none` + `PROOFCHAIN_COOKIE_SECURE=true` on HTTPS.
- **Owner:** DevOps/frontend.
- **Status:** Open.

## 2. P1 — High (pilot risk acceptance required)

### H-1 — No production ownership/uniqueness audit

- **Evidence:** test DB shows nullable `organization_id` columns and global unique constraints on `invoice_number`/`delivery_number`; production was not inspected.
- **Impact:** migration 001 may fail or collide on real data; cross-tenant duplicate numbers may exist.
- **Action:** run read-only counts of null/invalid ownership and duplicate numbers in production; remediate; then migrate.
- **Status:** Open.

### H-2 — Unbounded list endpoints

- **Evidence:** `/customers/`, `/invoices/`, `/payments/`, `/deliveries/`, `/purchase-orders/`, `/documents/`, `/audit-logs/`, `/investigations/` return all tenant rows.
- **Impact:** memory/latency growth, oversized audit pages, DoS-by-volume.
- **Action:** add `limit`/`offset` (default 100, max 500), paginate the UI.
- **Status:** Open (documented as S-2).

### H-3 — No CI pipeline / no git repository

- **Evidence:** directory is not a git repo; tests and probes were run manually; no automated gate.
- **Impact:** no history, no rollback, no reproducible verification on change.
- **Action:** initialise git, commit a baseline, add CI (tests, `pip-audit`, `node --check`), protect the main branch.
- **Status:** Open.

### H-4 — No malware scanning

- **Evidence:** `PROOFCHAIN_MALWARE_SCANNER=disabled` by default; ClamAV path exists but was not exercised.
- **Impact:** malicious uploads are structurally validated but not scanned.
- **Action:** enable ClamAV in production and monitor the fail-closed `503`.
- **Status:** Open.

## 3. P2 — Medium

| ID | Issue | Evidence | Action |
| --- | --- | --- | --- |
| M-1 | `invoices.status` not updated on payment; `payment_status`/`partially_paid_invoices` wrong | `INV-E2E-2001` shows `unpaid` with INR 100 000 paid; summary `partially_paid_invoices: 0` | Define status model (`Pending`/`Partially Paid`/`Paid`/`Overdue`) and update on payment create/update/delete |
| M-2 | REST document responses expose absolute `file_path` | `D:\…\uploads\org_118\<uuid>.pdf` in `DocumentResponse`; MCP strips it | Remove `file_path` from the response schema or return a logical ref |
| M-3 | Static frontend has no security headers | `python -m http.server` sends none | Add CSP, nosniff, frame-deny, referrer policy, HSTS at the edge |
| M-4 | No pagination/search server-side | same as H-2 | Add pagination + indexed search |
| M-5 | Validation `422` bypasses rate limiter | malformed bodies rejected before `enforce_auth_rate_limit` | Add a lightweight middleware limiter |
| M-6 | AI rate-limit message says “authentication requests” | 429 body on RAG/summaries/evaluation | Action-specific messages |
| M-7 | OCR quality on degraded scans is poor | token recall 0.7143, char accuracy 0.5217 | Add deskew/binarization preprocessing |
| M-8 | No live LLM evaluation | `real_llm_groq.configured=false` | Set `GROQ_API_KEY`, run evaluation, store results |
| M-9 | Tesseract path is machine-specific | `D:\Downloads\Tesseract\tesseract.exe` | Configure via PATH/env on deploy hosts |
| M-10 | Test DB shares the SQL Server instance with production | both on `localhost` | Use separate instances/credentials in production |

## 4. Defect fixed during this audit

### FIXED — Logout with a foreign refresh cookie

- **Before:** `POST /auth/logout` carrying a refresh cookie belonging to another user attempted to revoke it and returned `403`.
- **After (`backend/app/api/routes/auth.py`):** foreign cookie is ignored (not revoked), the caller’s own access token is revoked, the stale cookie is cleared (`Max-Age=0`), response `200 {"message":"Logged out successfully"}`.
- **Verification:** `auth_logout_results.txt` — foreign-cookie logout `200`, own access `401`, referenced cookie refresh `401`, logout-all `200` + both tokens `401`, logout without token `401`.
- **Regression:** `test_phase6_mcp.py`; full suite 50 passed.

## 5. P3 — Low / cosmetic

| ID | Issue | Action |
| --- | --- | --- |
| L-1 | PyMuPDF `fitz` deprecation warning | `import pymupdf` |
| L-2 | `/mcp/` returns `307` | Document `/mcp` (no slash) |
| L-3 | FastMCP update banner in logs | Disable update checks in production |
| L-4 | Reconciliation 404 wording is terse | Mention “upload a delivery challan document” |
| L-5 | No CSP on API JSON (not needed) | N/A |
| L-6 | Server banner via uvicorn headers | Consider proxy header scrubbing |
| L-7 | `pandas`/`pypdf` unused | Remove or justify |
| L-8 | Docs enabled by default in dev | Ensure `PROOFCHAIN_ENABLE_DOCS=false` in prod (default) |

## 6. Explicit non-issues (probed, found safe)

These looked suspicious but were verified as correct and are **not** defects:

- **SQL injection via `?search=`** — the parameter is ignored by `/customers/`; queries are ORM-parameterised; `'; DROP TABLE customers;--` left the table intact (row count 1 → 1). The probe’s “FAIL” label was a false positive based on expecting an error code.
- **Spoofed MCP `organization_id`** — rejected by the tool schema (`ValidationError`) before business logic; returned a masked safe error. Secure, though the named guard did not fire.
- **Path traversal filename** — `../../../../evil-traversal.pdf` stored as basename under `org_118/<uuid>.pdf`; no traversal.
- **`alg=none`, wrong signature, forged org, refresh-as-access, expired token** — all `401`.
- **CORS evil origin** — `400`, no `Access-Control-Allow-Origin`.
- **`X-Forwarded-For` spoofing** — ignored unless a trusted proxy is configured; rate limit still triggered.
- **Production placeholder JWT secret** — the probe expected one error string but got an earlier, equally fail-closed `RuntimeError` (“disallowed development/placeholder pattern”). Not a defect.

## 7. Blocking vs non-blocking summary

| Must close before production (P0) | May be accepted for a controlled pilot (P1) | First hardening sprint (P2) |
| --- | --- | --- |
| B-1 production migrations | H-1 ownership audit | M-1 invoice status |
| B-2 Redis + client | H-2 pagination | M-2 `file_path` |
| B-3 sentence-transformers (+ FAISS if configured) | H-3 git + CI | M-3 static headers |
| B-4 dependency lock + `pip-audit` | H-4 ClamAV | M-4 search/pagination |
| B-5 same-site session restore | | M-5 middleware limiter |
| | | M-6..M-10 |

## 8. Go/no-go recommendation

**NO-GO for production** in the current state. **GO for a controlled pilot** on the isolated test database with:

- the five P0 items either closed or covered by a signed risk acceptance,
- a single worker with the in-memory store (pilot only),
- hash-fallback RAG clearly labelled as non-production,
- no real customer data until B-1/B-2/B-3 are closed,
- daily review of `audit_logs` and `security_probe_results` style checks.

Final readiness status: **C**.
