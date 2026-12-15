# BACKEND TEST REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Test runner:** pytest 9.2.0, Python 3.14.0
- **Collection:** 50 tests across 7 test modules
- **Results:**
  - Without test-DB env: **42 passed, 8 skipped**
  - With `PROOFCHAIN_TEST_DB_NAME=ProofChainAI_Test PROOFCHAIN_TEST_DB_SERVER=localhost`: **50 passed, 0 skipped**
  - After applying migration 002 to the test DB: **50 passed** (42.09 s)
- **Verdict:** green. No test was modified, skipped, or weakened during this audit.

---

## 1. Commands used

```powershell
# Baseline (no SQL Server integration env)
.\venv\Scripts\python.exe -m pytest backend -q -rs

# Full SQL Server integration
$env:PROOFCHAIN_TEST_DB_NAME='ProofChainAI_Test'
$env:PROOFCHAIN_TEST_DB_SERVER='localhost'
.\venv\Scripts\python.exe -m pytest backend -q -rs

# Post-migration regression
.\venv\Scripts\python.exe -m pytest backend -q -rs
```

Output of the post-migration run:

```text
..................................................                       [100%]
=============================== warnings summary ===============================
venv\Lib\site-packages\fitz\__init__.py:17
  FutureWarning: The `fitz` API is deprecated and will be removed in future. Use `import pymupdf` instead.
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
50 passed, 1 warning in 42.09s
```

## 2. Per-module inventory

| Module | Tests | Area |
| --- | --- | --- |
| `test_auth.py` | 13 | Registration, Argon2, login, multi-org context, JWT expiry/invalid, auth required, role policy, validation/duplicates, refresh rotation, logout revocation, org switch, inactive user |
| `test_core_api.py` | 2 | Customer create/list; summary balances + overdue |
| `test_phase4_1_hardening.py` | 9 | Redis cross-worker revocation, Redis fail-closed, user-level revocation, JWT secret rotation, SQL Server TLS policy, cross-worker rate limiting, HttpOnly refresh cookie, production CORS/HTTPS/headers, document security headers/bomb protection/audit |
| `test_phase5_end_to_end.py` | 6 | Ingestion formats/MIME/dedupe/batch/delete; extraction multipage/OCR/DOCX/corrupt/retry; structured extraction + matching; RAG isolation/prompt injection/summaries; anomalies + evaluation RBAC; audit/production fail-closed/background/eval |
| `test_phase5_services.py` | 5 | Missing-value preservation, chunking hash/overlap, embedding dimension mismatch, explainable anomaly rules, repeatable evaluation metrics |
| `test_phase6_mcp.py` | 4 | MCP discovery/DB/docs/RAG/AI tools; RBAC + cross-tenant + revocation + guards; LangGraph MCP client resilience; SQL Server MCP tools + tenant isolation |
| `test_sqlserver_crud.py` | 7 | Customer/PO/invoice/payment/delivery CRUD in SQL Server transactions; tenant isolation; nested commit/rollback |
| `test_tenant_isolation.py` | 4 | Org isolation for core records; cross-tenant document association rejected; upload signature/filename sanitisation; path traversal rejected |
| **Total** | **50** | |

## 3. The 8 baseline skips

Without `PROOFCHAIN_TEST_DB_NAME`/`PROOFCHAIN_TEST_DB_SERVER`, the SQL Server integration tests skip by design:

- `test_sqlserver_crud.py` — **7 tests** (require a real SQL Server transaction)
- `test_phase6_mcp.py::test_phase6_sqlserver_mcp_tools_and_tenant_isolation` — **1 test**

That accounts for exactly **8 skipped**. Running with the test-DB env executed all 50.

The test harness also refuses to run SQL Server tests against a database whose name does not contain `test`/`integration`, which prevents accidental production testing.

## 4. Coverage highlights proven by the suite

- **Auth**: Argon2id hashing; HS256 JWT pinning; expiry; invalid signatures; refresh rotation and reuse rejection; logout revoking access + refresh; multi-org login requiring explicit org context; inactive user rejection.
- **RBAC**: viewer blocked from mutations; analyst blocked from destructive methods; admin/owner allowed.
- **Tenant isolation**: cross-tenant document association rejected; path traversal rejected; upload signature validation.
- **Document pipeline**: MIME/extension validation, decompression-bomb guards, corrupt-file handling, retry, batch upload, dedupe (after `document_metadata` exists).
- **Phase 5**: multipage OCR, DOCX path, structured extraction with missing-value preservation, chunk hash stability, embedding dimension mismatch, anomaly explainability, RAG isolation + prompt-injection blocking, summaries, evaluation RBAC, production fail-closed behaviour.
- **Phase 6 MCP**: tool discovery, DB/document/RAG/AI tools, RBAC, cross-tenant rejection, token revocation, LangGraph client resilience, SQL Server-backed MCP tools.

## 5. Defect fixed during the audit

`backend/app/api/routes/auth.py` — logout previously returned `403` and attempted to revoke a refresh cookie that belonged to a **different** user. Fix:

- A refresh cookie whose `sub` does not match the authenticated user is **ignored** (not revoked).
- The caller’s own access token is revoked.
- The stale cookie is cleared (`Max-Age=0`).
- Response is `200 {"message":"Logged out successfully"}`.

Regression cover already exists in `test_phase6_mcp.py`; the fix was additionally verified live (`auth_logout_results.txt`):

```text
LOGOUT_WITH_FOREIGN_COOKIE 200 {"message":"Logged out successfully"}
OWN_ACCESS_TOKEN_AFTER_LOGOUT 401
REFERENCED_COOKIE_TOKEN_REFRESH 401
LOGOUT_ALL 200
ACCESS_AFTER_LOGOUT_ALL 401
REFRESH_AFTER_LOGOUT_ALL 401
LOGOUT_WITHOUT_TOKEN 401
```

## 6. Warnings and non-failures

- `fitz` deprecation `FutureWarning` from PyMuPDF 2.2. Cosmetic; migrate to `import pymupdf`.
- No other warnings, no xfail/xpass, no flaky retries observed.
- Test run duration ~42 s (SQL Server-backed). Acceptable for CI.

## 7. Not covered by the automated suite

- Live MCP streamable-HTTP transport (covered separately by the live probe, 12 checks).
- Multi-worker process behaviour (single-process only; Redis path unit-tested but not run against a real Redis).
- Load/soak/concurrency (separate smoke probe).
- Real LLM (Groq) calls — no API key.
- Real `sentence-transformers` embeddings/FAISS — not installed.
- Browser/UI flows (covered by the frontend/E2E reports).

## 8. Recommendation

1. Keep the test-DB env in CI so all 50 run.
2. Add `--strict-markers`, `-W error::FutureWarning` (after the `fitz` migration), and coverage reporting.
3. Add a CI job that runs `pip-audit`.
4. Add a test asserting `file_path` is absent from `DocumentResponse` once finding S-1 is fixed.
5. Add a test asserting `invoices.status` transitions when a payment is posted (issue K-4).
