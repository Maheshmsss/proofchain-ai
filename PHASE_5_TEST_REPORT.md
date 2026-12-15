# ProofChain AI — Phase 5 Test Report

**Date:** 2026-12-11  
**Python Environment:** `D:\proofchain-ai\venv\Scripts\python.exe` (Python 3.14.0, pytest 9.2.0)

## 1. Executed Test Suites

| Check | Scope | Result |
|---|---|---|
| `venv\Scripts\python.exe -m pytest backend/tests -v -p no:cacheprovider` (with `PROOFCHAIN_TEST_DB_NAME=ProofChainAI_Test`) | All unit, auth, hardening, Phase 5, tenant isolation, and SQL Server CRUD tests | **45 passed, 0 failed, 0 skipped** (16.86s) |
| `test_auth.py` | Argon2id, JWT, login/register, refresh rotation, logout, multi-org switching, inactive user | **13 passed** |
| `test_core_api.py` | Customer CRUD + summary calculations | **2 passed** |
| `test_phase4_1_hardening.py` | Redis shared revocation/restart/fail-closed, user-level revocation, JWT secret/rotation, SQL Server TLS, multi-worker rate limiting, HttpOnly cookies, CORS/HTTPS, document bomb/ClamAV/audit | **9 passed** |
| `test_sqlserver_crud.py` | Customers, POs, invoices, payments, deliveries CRUD, tenant isolation, nested rollback on `ProofChainAI_Test` | **7 passed** |
| `test_tenant_isolation.py` | Cross-tenant isolation across records, documents, evidence graph, uploads, path traversal | **4 passed** |
| `test_phase5_services.py` | Structured extraction, chunking, embedding dimension check, anomaly rules, evaluation metrics | **5 passed** |
| `test_phase5_end_to_end.py` | End-to-end API coverage across Phases 5.1–5.8 (with mocked OCR/Groq where appropriate) | **5 passed** |
| `venv\Scripts\python.exe -m compileall -q backend scripts` | All backend & script Python syntax/bytecode | **PASS (exit 0)** |
| `node --check` on `frontend/js/**/*.js` | All frontend ES modules | **PASS** |
| OpenAPI inspection (`backend.main.app`) | Route registration check | **65 paths registered** |
| `ProofChainAI_Test` post-test count check | Transaction rollback verification | **0 rows across all tested tables** |

## 2. Mocking & Environment Notes

- External `pytesseract` OCR and `GroqClient.chat_completion` calls are mocked in `test_phase5_end_to_end.py` so automated tests remain deterministic without requiring live Groq API credits.
- Embeddings in `venv` use the deterministic 384-d `hash-fallback` provider because `sentence-transformers` is not installed in the current Python 3.14 `venv`.
- Phase 5 relational tables (`document_metadata`, `document_processing_runs`, `extracted_sections`, `structured_extractions`, `document_chunks`, `ai_summaries`, `anomaly_findings`, `ai_evaluation_runs`) are verified against SQLite in-memory tests; SQL Server execution of Migration 002 awaits explicit operator approval.
