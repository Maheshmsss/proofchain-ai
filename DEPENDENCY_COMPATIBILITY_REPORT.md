# DEPENDENCY COMPATIBILITY REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Host:** Windows 10 Pro 10.0.19045 (x64)
- **Runtime:** Python 3.14.0 in `.venv`
- **Package state:** `pip check` → **No broken requirements found.**
- **Verdict:** the installed set is internally consistent and the application runs on it, but `requirements.txt` is **not a lock file** and its pins do **not** match what was tested. Several optional production dependencies are missing. Fix before deployment.

---

## 1. Platform and native dependencies

| Component | Required / observed | Status |
| --- | --- | --- |
| Python | 3.14.0 | OK |
| OS | Windows 10 Pro 10.0.19045 | OK (Linux containers untested) |
| SQL Server | 2025 (RTM-GDR) 17.0.1165.4, service `MSSQLSERVER` Running | OK |
| ODBC driver | **ODBC Driver 18 for SQL Server** (17 also present) | OK |
| OCR | tesseract v5.5.3.20260724 / leptonica-1.87.0 at `D:\Downloads\Tesseract\tesseract.exe` | OK but **path is machine-specific** |
| Redis | **not installed / no service** | **Missing — blocker for production** |
| Node.js (static checks) | v26.5.0 | OK (dev-only) |

## 2. Declared vs installed (direct dependencies)

| Package | `requirements.txt` | Installed | Drift |
| --- | --- | --- | --- |
| fastapi | 0.142.2 | **0.165.2** | ahead |
| uvicorn | 0.49.0 | **0.56.0** | ahead |
| SQLAlchemy | 2.1.9 | **2.1.10** | ahead |
| pydantic | 2.13.4 | **2.14.4** | ahead |
| python-multipart | 0.0.32 | **0.0.34** | ahead |
| pyodbc | 5.3.0 | **5.5.0** | ahead |
| pymupdf | 2.2.0 | **2.2** (same release) | equivalent |
| pypdf | 7.2.0 | **not installed** | **missing** |
| pandas | 3.0.0 | **not installed** | **missing** |
| openpyxl | 3.1.5 | 3.1.5 | match |
| pillow | 12.2.0 | **13.0.0** | ahead (major) |
| pytesseract | 0.3.13 | 0.3.13 | match |
| PyJWT | 2.10.1 | 2.10.1 | match |
| argon2-cffi | 23.1.0 | 23.1.0 | match |
| fastmcp | `>=4.2.8,<5` | 4.2.8 | OK (range) |
| mcp | `>=2.3.0,<3` | 2.3.0 | OK (range) |
| langgraph | `>=1.3.2,<2` | 1.3.2 | OK (range) |
| langchain-core | `>=1.9.4,<2` | 1.9.4 | OK (range) |

Transitive packages that are not pinned anywhere: **starlette 1.10.0**, `langsmith 0.16.12`, `numpy 2.5.5`, `anyio`, `h11`, `click`, etc. FastAPI 0.165 + Starlette 1.10 is a very new combination; it works here (all tests and live calls passed), but it is not the combination the pins describe.

`requirements-dev.txt` contains:

```text
-r requirements.txt
pytest>=8.3,<10
httpx2>=2.18,<3
```

Installed: `pytest 9.2.0`, `httpx 0.29.0`, `httpx2 2.18.1`.

- `httpx2` is a separate package/distribution; the test client path depends on **httpx** (0.29.0 is installed but not declared directly).
- `requirements-dev.txt` should list `httpx` explicitly and pin `pytest` to a tested version.

## 3. Optional / missing capability packages

These are imported lazily and their absence degrades features rather than crashing the app:

| Package | Feature | Current behaviour |
| --- | --- | --- |
| `sentence-transformers` | Real embeddings | **Absent** → `DeterministicHashEmbeddingProvider` (`hash-fallback:…`). Production mode **refuses** hash embeddings. |
| `faiss-cpu` | FAISS vector store | Absent → local JSON/numpy store only |
| `groq` | Live LLM extraction/synthesis | Absent and `GROQ_API_KEY` unset → extractive/template fallback; evaluation reports `not_evaluated_no_api_key` |
| `redis` | Shared revocation + rate limiting | Absent; no server → in-memory dev store; production **fails closed** with `SharedStoreUnavailableError` |
| `alembic` | Migrations | Absent → manual SQL migrations |
| `ragas`, `deepeval` | Third-party evaluation metrics | Absent → built-in deterministic evaluator used |
| `python-docx` | DOCX extraction | Absent → DOCX path reports unsupported/degraded |
| `pandas`, `pypdf` | Declared in requirements | **Not installed** in the tested venv |

## 4. Compatibility results

Executed checks:

```powershell
.\venv\Scripts\python.exe --version        # Python 3.14.0
.\venv\Scripts\python.exe -m pip check     # No broken requirements found.
.\venv\Scripts\python.exe -m compileall -q backend   # exit 0
.\venv\Scripts\python.exe -c "import backend.main"   # 2.44 s (cold)
```

- Full backend test suite on Python 3.14: **50 passed** (with test DB env), **42 passed / 8 skipped** without.
- FastAPI 0.165 lazy-router behaviour verified: `app.openapi()["paths"]` = **65**; route enumeration via `app.routes` alone would under-report.
- Pydantic 2.14 model validation, `ConfigDict(from_attributes=True)`, and `Field` constraints behave as expected in live calls (422 on weak password, 422 on invalid id type).
- SQLAlchemy 2.1.10 + pyodbc 5.5.0 + ODBC 18: connection, transaction rollback fixtures, and `OUTPUT`/identity behaviour all passed.
- PyMuPDF 2.2 emits a `fitz` deprecation `FutureWarning`; code should migrate to `import pymupdf`. Non-breaking today.

## 5. Risks and required actions

| # | Risk | Severity | Action |
| --- | --- | --- | --- |
| D-1 | `requirements.txt` is not what runs in the tested environment (7 version drifts, 2 missing packages) | High | Regenerate a lock file from the tested venv (`pip freeze`) and commit it; or install exactly the pins into a clean venv and re-run the suite |
| D-2 | `pandas`/`pypdf` declared but unused/absent | Medium | Remove if truly unused, or install and verify the code paths that reference them |
| D-3 | `requirements-dev.txt` declares `httpx2` but not `httpx` | Medium | Add `httpx` with a tested pin; clarify whether `httpx2` is intentional |
| D-4 | No lock file / hashes; `fastmcp`, `mcp`, `langgraph` use open ranges | High | Pin exact versions for production builds; use a private index or hash-checking install |
| D-5 | `sentence-transformers`, `faiss-cpu`, `groq`, `redis` absent | **Blocker** | Install per `PHASE_5_DEPLOYMENT_GUIDE.md` for production; otherwise RAG/LLM/rate limiting are degraded or fail closed |
| D-6 | Tesseract path is absolute and machine-specific | Medium | Configure via `TESSERACT_CMD` / PATH on the deployment host; document |
| D-7 | No dependency vulnerability scan | Medium | Run `pip-audit` (or `safety`) in CI and block on high findings |
| D-8 | Python 3.14 is very new; some wheels may lag on other hosts | Medium | Standardise the production Python version and test the image on the target OS |
| D-9 | Redis client package also absent | **Blocker** | `pip install redis` and provide `PROOFCHAIN_REDIS_URL` |

## 6. Reproducible setup command (recommended)

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
# production extras:
.\venv\Scripts\python.exe -m pip install sentence-transformers faiss-cpu groq redis
# dev:
.\venv\Scripts\python.exe -m pip install pytest httpx
.\venv\Scripts\python.exe -m pip freeze > requirements.lock.txt
```

Then re-run `pytest backend` and the probes in this audit before promoting the build.

**Conclusion:** the application is compatible with the installed stack (all tests and live flows passed), but the declared dependency set is stale and incomplete. Treat dependency pinning and the missing production extras as release blockers, not as optional cleanup.
