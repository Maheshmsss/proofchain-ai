# PRE-DEPLOYMENT MASTER AUDIT — PROOFCHAIN AI

- **Audit date:** 2026-12-12
- **Project:** `D:\proofchain-ai - Copy` — FastAPI backend + vanilla JS frontend + MCP server
- **Auditor:** AI pre-deployment verification (independent, evidence-driven)
- **Production database:** `ProofChainAI` — **not read, not written, not migrated**
- **Verification database:** `ProofChainAI_Test` — isolated; migration 002 applied here only
- **Final readiness:** ### **C**
- **One-line verdict:** **Functionally complete, security-hardened, and tenant-isolated — but not production-deployable until the five P0 blockers (production migrations, Redis, real embeddings, dependency lock, same-site sessions) are closed.**

---

## 1. Readiness determination

| Status | Meaning | Applies? |
| --- | --- | --- |
| **A** | Production-ready as-is; no blockers | No |
| **B** | Production-ready with minor, non-blocking issues | No |
| **C** | **Conditionally ready** — code is sound for a controlled pilot, but explicit P0 blockers must be closed before production | **Yes** |
| **D** | Not ready; fundamental defects | No |

**Why C and not B:** four of the five P0 items are environmental/deployment (production DB not migrated, no Redis, no real embedder, no dependency lock) plus one cross-site session defect. None is a fundamental code defect; all are closable with known, documented steps.

**Why C and not D:** 50/50 backend tests pass, all live flows work end-to-end, 41/44 security probes pass with the three flags explained (one real low/medium finding, two environment artefacts), tenant isolation is proven live across REST/documents/RAG/MCP, and no critical/high vulnerability was reproduced.

## 2. Scope and method

Stages executed in order:

1. Repository discovery and architecture mapping
2. Environment and dependency verification
3. Database safety and schema state
4. Backend startup, health, API surface
5. Authentication, RBAC, tenant isolation
6. Core business CRUD and financial roll-ups
7. Document ingestion, storage, extraction
8. RAG indexing, retrieval, citations
9. MCP server verification
10. Security controls
11. Performance smoke testing
12. Frontend verification
13. Reports and readiness

Methods: source reading, `pytest`, live HTTP calls, live MCP JSON-RPC over streamable HTTP, browser UI flows, database inspection on the test DB, subprocess production-config probes, negative upload matrix, two-tenant isolation, and a 44-check security probe.

## 3. Evidence at a glance

| Area | Evidence | Result |
| --- | --- | --- |
| Test suite | `pytest backend` with test DB | **50 passed, 0 skipped** (42 s) |
| OpenAPI surface | `app.openapi()["paths"]` | **65 paths**, 19 routers |
| Backend health | `GET /health`, `GET /ready` | 200 / 200 on test DB |
| Auth | 16 negative/positive checks | all correct (`401`/rotation/reuse/logout) |
| Tenant isolation | org 118 vs org 119 live | **`TENANT_ISOLATION_LIVE_PASS`** |
| Documents | 12-case upload matrix | all rejected correctly; traversal neutralised |
| RAG | index + query + citation | grounded, 1 chunk, similarity 0.546 |
| AI evaluation | stored runs 1 & 2 | `failed_cases: []`, metrics below |
| MCP | 12 live checks | 11 pass; 1 safe-denial wording; 30 tools |
| Security | 44 probes | 41 pass; 1 real finding (`file_path`), 2 environment |
| Production guards | 10 subprocess checks | all fail closed (one probe label false-negative) |
| Performance | smoke | `/health` 605 req/s @ c5; DB read p50 49 ms; RAG limited by 20/min |
| Frontend | 11 modules + browser E2E | `node --check` all pass; no uncaught errors |

## 4. What is implemented, tested, and verified

This distinction is deliberate: **implemented** = code exists; **tested** = executed; **verified** = executed with observable evidence matching the expected control.

| Capability | Implemented | Tested | Verified | Notes |
| --- | --- | --- | --- | --- |
| Multi-tenant org/user/membership model | Yes | Yes | Yes | 4 roles; org-scoped JWT |
| Registration/login/refresh/logout/logout-all | Yes | Yes | Yes | Argon2id; rotation + reuse revocation |
| RBAC on REST | Yes | Yes | Yes | viewer/analyst/admin/owner |
| Tenant filtering on REST | Yes | Yes | Yes | live two-tenant 404/empty |
| Customer/PO/invoice/payment/delivery CRUD | Yes | Yes | Yes | audit rows in same transaction |
| Financial summary + investigations | Yes | Yes | Yes | arithmetic correct; status label bug (K-4) |
| Document upload validation | Yes | Yes | Yes | MIME/magic/size/zip-bomb/traversal |
| Document extraction (PDF/OCR) | Yes | Yes | Yes | 1-page PDF + Tesseract fixtures |
| Duplicate detection | Yes | Yes | Yes (post-migration) | `409` after 002; degraded before |
| RAG index/retrieve/citations | Yes | Yes | Yes | hash fallback only |
| RAG tenant isolation | Yes | Yes | Yes | `grounded=false`, 0 chunks |
| Prompt-injection sanitisation | Yes | Yes | Yes | block rate 1.0 |
| AI summaries | Yes | Yes | Yes | draft + citations + review |
| Anomaly detection | Yes | Yes | Yes | explainable finding |
| AI evaluation framework | Yes | Yes | Yes | 2 stored runs |
| MCP auth + 30 tools | Yes | Yes | Yes | JWT, RBAC, tenant |
| MCP audit logging | Yes | Yes | Yes | allow/deny/error rows |
| Security headers/CORS/rate limits | Yes | Yes | Yes | 41/44 probes |
| Production fail-closed config | Yes | Yes | Yes | 10 subprocess checks |
| Frontend flows | Yes | Yes | Yes | browser E2E |
| Real embeddings | No | No | No | package absent |
| Live LLM | No | No | No | no API key |
| Redis multi-worker | No | No | No | no Redis |
| Production migrations | No | No | No | test DB only |
| Pagination | No | No | No | unbounded lists |
| Session restore cross-site | No | No | No | `SameSite=lax` |

## 5. Key verified numbers

### Business chain (org 118)

| Item | Value |
| --- | --- |
| Invoice | INV-E2E-2001, INR 250 000 |
| Payment | PAY-E2E-3001, INR 100 000 |
| Summary | payments 100 000 / outstanding 150 000 |
| Delivery | DEL-E2E-4001, 40 units |
| Audit rows | 67 |

### AI evaluation (run 2)

| Metric | Value |
| --- | --- |
| Structured extraction P/R/F1 | 1.0 / 1.0 / 1.0 |
| OCR synthetic char accuracy | 0.9865 |
| RAG precision@k / recall@k / MRR | 0.2 / 1.0 / 1.0 |
| Faithfulness / citation correctness | 1.0 / 1.0 |
| Injection block rate | 1.0 |
| Anomaly P/R/FPR | 1.0 / 1.0 / 0.0 |
| Embedding model | `hash-fallback:…` (**not production**) |

### Performance (local, single worker)

| Endpoint | p50 | p95 | Throughput |
| --- | --- | --- | --- |
| `/health` c5 | 7.65 ms | 11.73 ms | 605 req/s |
| `/customers/` c5 | 49.1 ms | 67.3 ms | 95.6 req/s |
| RAG query c3 | 45.8 ms | 57.8 ms | limited by 20/min |

## 6. Findings

### Fixed during the audit

- **Logout with a foreign refresh cookie** returned `403` and targeted another user’s token. Fixed in `backend/app/api/routes/auth.py`; verified live and by the suite.

### Open — P0 blockers

1. **B-1 Production DB not migrated** (001/002).
2. **B-2 Redis absent**; production fails closed.
3. **B-3 Real embeddings absent**; production RAG cannot start.
4. **B-4 Dependency manifest not reproducible**; 7 drifts + missing packages + no lock.
5. **B-5 Cross-site session restore broken** with `SameSite=lax`.

### Open — notable non-blocking

- **M-1** invoice `status` not updated on payment → `payment_status=unpaid` with INR 100 000 paid.
- **M-2** REST document responses expose absolute `file_path`.
- **M-3** static frontend served without security headers.
- **M-4** unbounded list endpoints.
- **M-5** `422` validation bypasses rate limiting.
- **M-6** AI 429 message says “authentication requests”.
- **M-7** degraded-scan OCR quality (token recall 0.71).
- **M-8** no live LLM evaluation.
- **H-3** no git repo / no CI.
- **H-4** ClamAV disabled.

Full detail, evidence and remediation: `KNOWN_ISSUES_AND_BLOCKERS.md`.

## 7. Security posture

- JWT HS256 pinned; Argon2id; rotating refresh tokens; reuse detection revokes all user sessions; logout/logout-all correct.
- All tested auth bypasses failed (`alg=none`, wrong signature, forged org, unknown subject, refresh-as-access, expired).
- Tenant isolation: REST 404/empty, documents 404, RAG 0 chunks, MCP denied.
- Upload hardening: magic bytes, MIME, size, zip-bomb, traversal, tenant directory, UUID filenames.
- Production fail-closed: docs off, weak/placeholder secret rejected, wildcard CORS rejected, Redis required, DB encryption required, TrustServerCertificate rejected, MCP auth mandatory, secure cookie, HTTPS forced.
- Residual: `file_path` disclosure, no CSP on static host, optional malware scanning, no Redis cross-worker test.

No critical or high-severity vulnerability was reproduced. See `SECURITY_AUDIT_REPORT.md`.

## 8. Deliverables

All 13 reports exist in the project root:

1. `PRE_DEPLOYMENT_MASTER_AUDIT.md` (this file)
2. `PHASE_WISE_VERIFICATION_REPORT.md`
3. `SECURITY_AUDIT_REPORT.md`
4. `DATABASE_SAFETY_REPORT.md`
5. `DEPENDENCY_COMPATIBILITY_REPORT.md`
6. `BACKEND_TEST_REPORT.md`
7. `FRONTEND_TEST_REPORT.md`
8. `AI_RAG_EVALUATION_REPORT.md`
9. `MCP_VERIFICATION_REPORT.md`
10. `PERFORMANCE_TEST_REPORT.md`
11. `END_TO_END_TEST_REPORT.md`
12. `PRODUCTION_DEPLOYMENT_CHECKLIST.md`
13. `KNOWN_ISSUES_AND_BLOCKERS.md`

Supporting evidence files captured during the audit:

`security_probe_results.txt`, `mcp_probe_results.txt`, `phase5_live_results.txt`, `functional_api_results.txt`, `e2e_finish_results.txt`, `auth_logout_results.txt`, `prod_config_results.txt`, `pytest_after_migration.txt`, `logs_backend_security.txt`, `logs_mcp_live.txt`, `rate_limit_results.txt`, `e2e_artifacts/e2e_invoice.pdf`.

Probe scripts were kept outside the repository (temp directory) to avoid polluting the project. The only source change is the logout fix.

## 9. Path to production

1. Close **B-1…B-5** (see checklist).
2. Run the full suite and the smoke matrix against staging with real embeddings/Redis.
3. Re-run the 44 security probes and the 12 MCP probes; fix M-1/M-2 in the first sprint.
4. Load test with representative data.
5. Sign the deployment checklist.

**Estimated effort:** migrations + Redis + embeddings + lock file are configuration/deployment work (days, not redesign). The invoice-status and pagination changes are small, contained backend changes that need tests.

## 10. Auditor statement

> Every result in this audit was produced by executing the stated command or request against the running system or the isolated test database. Nothing is marked verified without observable evidence. The production database was never modified. Where a probe produced a misleading label (SQL “injection” false positive, MCP schema-level spoof rejection, production placeholder-secret error string), the report explains the discrepancy rather than claiming a pass or a fail. Defects were documented, not silently patched; the single exception is the logout defect, which is explicitly called out and tested.

**FINAL PRE-DEPLOYMENT STATUS: C — conditionally ready; NO-GO for production until B-1…B-5 are closed.**
