# SECURITY AUDIT REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Scope:** FastAPI backend + static frontend + MCP server, exercised live on `127.0.0.1`
- **Environment:** development mode, `PROOFCHAIN_DB_NAME=ProofChainAI_Test`, single uvicorn worker
- **Method:** source review, live HTTP probes (44 checks), live MCP probes (12 checks), production-mode fail-closed subprocess checks (10 checks), negative upload matrix
- **Production database:** untouched
- **Overall security verdict:** **strong baseline** — no critical or high-severity vulnerability was found in the executed tests. Two LOW/Medium findings and several deployment hardenings remain (below).

Status legend: **PASS** = control observed working; **FAIL** = control absent or weaker than claimed (finding); **N/A** = out of scope/untestable in this environment.

---

## 1. Authentication and token handling

| # | Control | Test | Result |
| --- | --- | --- | --- |
| A1 | Protected endpoint requires bearer token | `GET /customers/` with no header | PASS `401` + `WWW-Authenticate: Bearer` |
| A2 | Malformed token rejected | `Bearer not-a-token` | PASS `401` |
| A3 | Algorithm confusion rejected | token signed with `alg=none` | PASS `401` |
| A4 | Wrong signature rejected | HS256 token signed with a different secret | PASS `401` |
| A5 | Unknown subject rejected | valid signature, `sub=99999999` | PASS `401` |
| A6 | Forged organisation claim rejected | valid signature, `org=424242` (no membership) | PASS `401` |
| A7 | Token type confusion rejected | refresh token sent as access token | PASS `401` |
| A8 | Expired token rejected | valid signature, `exp` in the past | PASS `401` |
| A9 | Refresh rotation | refresh → new cookie, old cookie rejected on replay | PASS; reuse triggers global user-token revocation (observed) |
| A10 | Logout revokes own access token | logout with own token + own cookie | PASS token `401` afterwards, `Set-Cookie … Max-Age=0` |
| A11 | Logout must not revoke another user's cookie | regression test in `test_phase6_mcp.py` + live run | PASS `200`, no `403`, stale cookie cleared |
| A12 | Logout-all | `POST /auth/logout-all` then reuse tokens | PASS access `401`, refresh `401` |
| A13 | Password storage | DB inspection | PASS `$argon2id$v=` Argon2id hashes |
| A14 | Password policy | 12-char minimum enforced; complexity not required | PASS (minimum only) |
| A15 | No account lockout / unlimited attempts | login rate limit per IP **and** per account (10/min) | PASS rate-limited; no permanent lockout |
| A16 | JWT algorithm pinned | `algorithms=["HS256"]` in `decode_token` | PASS by review |

**Residual risk:** access tokens are 15 minutes with no server-side introspection for every call beyond revocation checks; acceptable for this design. Refresh tokens are 30 days and rotated.

## 2. Session / cookie configuration

| # | Control | Observation | Result |
| --- | --- | --- | --- |
| B1 | Refresh cookie `HttpOnly` | `HttpOnly` present | PASS |
| B2 | Refresh cookie scoped | `Path=/auth`, not sent to business endpoints | PASS |
| B3 | `Secure` flag | `true` in production (subprocess check), `false` in dev | PASS (enforced in prod) |
| B4 | `SameSite` | `lax` (configurable via `PROOFCHAIN_COOKIE_SAMESITE`) | PASS for same-site deployment |
| B5 | CSRF exposure | refresh/logout use cookie + JSON body; business endpoints use Authorization header with `credentials: same-origin` | LOW residual |
| B6 | Session restore across reload with cross-site frontend | reload with 5500 → 8000 topology | **FAIL** (see Finding S-3) |

## 3. Authorisation and tenant isolation

| # | Control | Test | Result |
| --- | --- | --- | --- |
| C1 | All business queries filtered by `organization_id` | source review of every route + ORM query | PASS |
| C2 | Cross-tenant read | tenant B `GET /documents/1` | PASS `404` |
| C3 | Cross-tenant delete | tenant B `DELETE /customers/97` | PASS `404` |
| C4 | Cross-tenant download | tenant B document download | PASS `404` |
| C5 | Cross-tenant RAG | tenant B query over tenant A index | PASS `grounded=false`, 0 chunks |
| C6 | Cross-tenant listings | customers/invoices lists | PASS B sees `[]` |
| C7 | Viewer cannot write | `POST /customers/`, `DELETE /customers/97` | PASS `403` |
| C8 | Viewer cannot run AI evaluation | `POST /ai/evaluation/run` | PASS `403` |
| C9 | MCP tenant binding | spoofed `organization_id` in tool args | PASS denied + audit |
| C10 | MCP tool RBAC matrix | viewer → analyst-only / admin-only tools | PASS denied with audit rows |
| C11 | Organisation switching | switch organisation re-issues tokens for the target membership | PASS by test suite |
| C12 | Missing ownership rows | migration readiness: `null_org_rows=0` in test DB | PASS in test DB; production not inspected |

## 4. Transport and response hardening

| # | Control | Observation | Result |
| --- | --- | --- | --- |
| D1 | `X-Content-Type-Options` | `nosniff` on `200` and `401` | PASS |
| D2 | `X-Frame-Options` | `DENY` | PASS |
| D3 | `Referrer-Policy` | `strict-origin-when-cross-origin` | PASS |
| D4 | `Permissions-Policy` | geolocation/microphone/camera disabled | PASS |
| D5 | HSTS | absent over HTTP (correct); emitted when HTTPS/force-HTTPS | PASS |
| D6 | HTTPS redirect | `get_force_https()` defaults to `true` in production | PASS |
| D7 | Cache headers on auth | `Cache-Control: no-store` under `/auth/*` | PASS |
| D8 | CORS allow-list | default dev origins `http://127.0.0.1:5500`, `http://localhost:5500`; wildcard rejected in production | PASS |
| D9 | CORS evil origin | preflight from `http://evil.example.com` | PASS `400`, no ACAO header |
| D10 | CORS credentials + wildcard | startup guard | PASS `RuntimeError` in production |
| D11 | Content-Security-Policy | none on API responses | N/A (static frontend must add CSP) |
| D12 | Security headers on static frontend | `python -m http.server` | **FAIL** (Finding S-4) |
| D13 | OpenAPI/docs exposure | enabled in dev, disabled by default in production | PASS |
| D14 | Server banner/version leakage | uvicorn headers only | LOW residual |

## 5. Input handling and injection

| # | Control | Test | Result |
| --- | --- | --- | --- |
| E1 | SQL injection (search) | `?search=' OR 1=1--` | PASS `200`, only own row returned (param ignored; ORM parameterised) |
| E2 | SQL injection (destructive) | `?search='; DROP TABLE customers;--` | PASS table intact, row count unchanged |
| E3 | SQL construction review | grep for f-string/`%` SQL in `backend/**/*.py` | PASS all `text()` usages are static or bound parameters |
| E4 | ID type confusion | `/customers/not-an-int` | PASS `422` |
| E5 | Missing record | `/customers/999999999` | PASS `404` |
| E6 | Upload executable renamed `.pdf` | magic-byte check | PASS `400` |
| E7 | Upload empty file | 0-byte `.csv` | PASS `400` |
| E8 | Upload unsupported extension | `.exe` | PASS `400` |
| E9 | MIME/extension mismatch | `.pdf` declared `text/html` | PASS `400` |
| E10 | Oversized upload | 10 MB + 2 KB | PASS `413` |
| E11 | Invalid category | arbitrary string | PASS `400` |
| E12 | Path traversal filename | `../../../../evil-traversal.pdf` | PASS basename stored, UUID on disk, tenant dir |
| E13 | Zip/decompression bomb | entry count / ratio / extracted size guards | PASS by review + tests |
| E14 | Malware scanning | ClamAV optional (`PROOFCHAIN_MALWARE_SCANNER=disabled` default) | See Finding S-5 |
| E15 | Duplicate detection | same content re-uploaded | PASS `409` **after** migration 002 (see S-6) |
| E16 | Unknown query params | `search` ignored by `/customers/` | PASS (not an injection; documented) |
| E17 | Pagination / result caps | list endpoints return all rows | Finding S-2 |

## 6. Abuse resistance

| # | Control | Test | Result |
| --- | --- | --- | --- |
| F1 | Login rate limit | 10/min per IP and per account | PASS `401×7 → 429`, `Retry-After: 60` |
| F2 | Register rate limit | 5/min | PASS `409×5 → 429` |
| F3 | Refresh rate limit | 30/min | PASS by config/source |
| F4 | AI rate limit | 20/min per IP+account | PASS `429` observed under concurrent RAG queries |
| F5 | Proxy header spoofing | 11 logins with rotating `X-Forwarded-For` | PASS still `429` (header ignored) |
| F6 | Rate-limit fail-open | dev memory store; prod requires Redis, fails closed | PASS by subprocess (`SharedStoreUnavailableError`) |
| F7 | Validation failures bypass limiter | invalid body → `422` before limiter runs | LOW Finding S-7 |
| F8 | Rate-limit audit | `rate_limit_exceeded` rows written | PASS (audit_logs) |
| F9 | Error message for AI limit | says “Too many authentication requests” | LOW Finding S-8 |

## 7. Production fail-closed configuration (subprocess evidence)

| # | Control | Result |
| --- | --- | --- |
| G1 | Docs/OpenAPI disabled by default | PASS `False` |
| G2 | Short JWT secret rejected | PASS `RuntimeError: … at least 32 characters` |
| G3 | Placeholder/dev JWT secret rejected | PASS `RuntimeError: … disallowed development/placeholder pattern` |
| G4 | Wildcard CORS rejected | PASS `RuntimeError: Wildcard CORS origin '*' …` |
| G5 | Redis required for revocation/rate limiting | PASS `SharedStoreUnavailableError: PROOFCHAIN_REDIS_URL must be configured…` |
| G6 | `PROOFCHAIN_DB_ENCRYPT=false` rejected | PASS `RuntimeError` |
| G7 | `TrustServerCertificate=true` rejected | PASS `RuntimeError` |
| G8 | MCP auth cannot be disabled | PASS `RuntimeError: MCP authentication cannot be disabled in production.` |
| G9 | Refresh cookie `Secure` | PASS `True` |
| G10 | HTTPS forced | PASS `True` |

## 8. Secrets and repository hygiene

- No `.env` committed; only `.env.example`.
- Grep for the audited JWT secret, the E2E password and `api_key =` assignments across backend/frontend/scripts found no hardcoded secrets (only `get_groq_api_key()` lookups in `groq_client.py`).
- Runtime uploads under `backend/app/uploads/` are not source; they must be excluded from any release artefact and backed up separately.
- No git repository exists, so secret-scanning history and rollback are unavailable (process risk, not a code vulnerability).

## 9. Findings

### S-1 — Document API exposes absolute server file paths (LOW/MEDIUM)

`GET /documents/`, `GET /documents/{id}`, upload responses and status responses include `file_path`, e.g. `D:\proofchain-ai - Copy\backend\app\uploads\org_118\<uuid>.pdf`. This discloses host layout and usernames. The MCP document tools already strip this field (asserted in `test_phase6_mcp.py`), and the frontend hides it, so the exposure is REST-only. Recommended fix: remove `file_path` from `DocumentResponse` (keep it in the ORM), update the one hardening test that currently asserts the path is present, and return a logical `document_ref` instead. Not changed during this audit because it alters a public response contract.

### S-2 — Unbounded list endpoints (MEDIUM, scalability)

`/customers/`, `/invoices/`, `/payments/`, `/deliveries/`, `/purchase-orders/`, `/documents/`, `/audit-logs/`, `/investigations/` return every row for the tenant with no pagination. MCP equivalents do paginate (`limit`/`offset`, default 50). Large tenants will produce slow responses, memory spikes and oversized audit pages. Recommended: add `limit`/`offset` (default 100, max 500) without changing existing default behaviour for small datasets, and paginate the frontend.

### S-3 — Cross-site refresh cookie breaks session restore (MEDIUM, deployment)

With the frontend on `http://127.0.0.1:5500` and the API on `http://127.0.0.1:8000`, the `SameSite=lax` refresh cookie is not sent on XHR, so a page reload drops the session (verified in browser: reload → login gate; console `401 /auth/refresh`). Fix by serving UI and API from the same site behind one reverse proxy (recommended), or set `PROOFCHAIN_COOKIE_SAMESITE=none` with `PROOFCHAIN_COOKIE_SECURE=true` over HTTPS. Documented in the deployment checklist.

### S-4 — Static frontend served without security headers (LOW/MEDIUM)

`python -m http.server` sends no CSP, `X-Frame-Options`, `nosniff` or HSTS. The API sets these headers, but they do not apply to the HTML/JS origin. Production must serve the SPA from a hardened web server or reverse proxy that adds: `Content-Security-Policy` (no inline script beyond what the app needs), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, HSTS.

### S-5 — Malware scanning disabled by default (LOW)

`PROOFCHAIN_MALWARE_SCANNER` defaults to `disabled`, so uploads are validated structurally (magic bytes, MIME, archive safety, size) but not scanned. Acceptable for development; production should enable ClamAV (`clamav`) and monitor the fail-closed `503` path.

### S-6 — Duplicate-upload protection depends on migration 002 (MEDIUM, environment)

Before migration 002, `document_metadata` did not exist, so the SHA-256 duplicate check silently allowed re-uploads (observed `200`). After applying 002 to the test DB the same content returned `409`. Production must run 002 before upload features are exposed.

### S-7 — Body-validation failures bypass the rate limiter (LOW)

Pydantic rejects malformed bodies with `422` before the handler (and therefore before `enforce_auth_rate_limit`). An attacker can send unlimited invalid requests. Password hashing and DB writes are still gated, so exploitation value is low; a middleware-level limiter would close the gap.

### S-8 — AI rate-limit message mentions “authentication requests” (LOW, cosmetic)

AI endpoints (RAG query, summaries, evaluation, extraction) reuse the auth limiter and return `Too many authentication requests. Please try again later.` with `429`. The status code and `Retry-After` are correct; the wording is misleading. Recommend action-specific messages.

## 10. Explicitly not verified

- Redis-backed revocation/rate limiting across multiple workers (no Redis service available).
- ClamAV scanning path (disabled in this environment).
- WAF, TLS termination, certificate validation and HSTS in a real edge deployment.
- Brute-force resistance at internet scale (only local per-minute limits were exercised).
- Secrets management/KMS integration.
- Dependency CVE scanning (no `pip-audit`/`safety` run; see dependency report).

## 11. Security conclusion

The application implements a coherent, defence-in-depth security model: verified JWT (HS256, pinned), Argon2id passwords, rotating refresh tokens with reuse detection, strict per-request tenant filtering, role-based write controls, upload hardening, prompt-injection guards, MCP authentication/RBAC/tenant binding, audit logging, and production fail-closed configuration. No critical/high issue was reproduced. The items above are hardening and deployment prerequisites; none of them alone blocks the *code*, but S-3, S-6 and the missing Redis/embedding dependencies block a *production rollout*.
