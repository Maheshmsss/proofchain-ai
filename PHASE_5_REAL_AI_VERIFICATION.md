# ProofChain AI — Real AI & Dependency Verification Report

**Audit Date:** 2026-12-11  
**Target Python Runtime:** `D:\proofchain-ai\venv\Scripts\python.exe` (**Python 3.14.0**, Windows 11)  
**OCR Engine Detected:** Tesseract `5.5.3.20260724` (`pytesseract==0.3.13`)

---

## 1. Runtime & Dependency Audit

Verified directly via `venv\Scripts\python.exe -m pip list`:

| Component | Required / Configured For | Installed in `venv`? | Installed Version | Impact / Limitation |
|---|---|---|---|---|
| **FastAPI / Uvicorn / Pydantic** | API & schema validation | Yes | `fastapi 0.165.2`, `uvicorn 0.56.0`, `pydantic 2.14.4` | Working (`requirements.txt` pins stale `fastapi==0.142.2`) |
| **SQLAlchemy / pyodbc** | SQL Server ORM & ODBC Driver 18 | Yes | `SQLAlchemy 2.1.10`, `pyodbc 5.5.0` | Working (`requirements.txt` pins `2.1.9` / `5.3.0`) |
| **PyMuPDF / openpyxl / Pillow / pytesseract** | PDF, XLSX, Image & OCR processing | Yes | `pymupdf 2.2`, `openpyxl 3.1.5`, `pillow 13.0.0`, `pytesseract 0.3.13` | Working (`fitz` deprecation warning logged by PyMuPDF 2.2) |
| **NumPy** | Local vector similarity math | Yes | `numpy 2.5.5` | Working |
| **Groq Python SDK (`groq`)** | LLM structured extraction, RAG synthesis, AI summaries | **NO** | *(Client uses stdlib `urllib.request` in `groq_client.py`)* | `GroqClient` works via HTTPS without `groq` SDK, **but** live calls unverified (`GROQ_API_KEY` empty) |
| **Sentence Transformers (`sentence-transformers`)** | Production 384-d `all-MiniLM-L6-v2` embeddings | **NO** | Missing | **PRODUCTION BLOCKER:** Production fails closed (`503`) until installed; dev/test uses `DeterministicHashEmbeddingProvider` |
| **FAISS (`faiss-cpu`)** | Production FAISS vector index (`VECTOR_STORE_TYPE=faiss`) | **NO** | Missing | `VECTOR_STORE_TYPE=faiss` now fails closed (`503`); `local` NumPy JSON store works cleanly in dev/test |
| **python-docx (`docx`)** | Full DOCX parsing | **NO** | Missing | Uses built-in `zipfile` + `xml.etree.ElementTree` `word/document.xml` fallback in `phase5_extraction.py` |
| **Redis client (`redis`)** | Multi-worker JWT revocation & rate limiting | **NO** | Missing | Production Redis revocation/rate limit requires `redis` package + reachable Redis server |
| **Ragas / DeepEval** | Optional offline LLM evaluation | **NO** | Missing | Intentionally optional offline evaluation libraries |

### Exact Installation Notes (Do Not Upgrade Python 3.14 Without Approval)
For staging/production Linux/Windows environments, verify binary wheel availability (note `faiss-cpu` and PyTorch wheels on Python `3.14` may require Python `3.11`/`3.12` containers if `pip` cannot resolve prebuilt wheels for `cp314`):
```powershell
pip install groq sentence-transformers faiss-cpu python-docx redis
# Optional offline evaluation only:
pip install ragas deepeval
```

---

## 2. Separated Evaluation Results (`dataset_version: synthetic-phase5-v2.0`)

Executed live via:
`venv\Scripts\python.exe -c "import json; from backend.app.evaluation.ai_evaluation_service import run_offline_evaluation; print(json.dumps(run_offline_evaluation(include_real_ocr=True), indent=2))"`

### A. Synthetic Benchmark Metrics (Deterministic Offline Baseline)
- **Embedding Model Used:** `hash-fallback:sentence-transformers/all-MiniLM-L6-v2` *(NOT real semantic embeddings)*
- **Structured Extraction (`5` cases incl. missing-field `must_be_null` guards):**
  - `precision`: `1.0`, `recall`: `1.0`, `f1`: `1.0`, `no_fabrication_pass_rate`: `1.0`
- **Synthetic OCR String Sim (`2` cases):** `character_accuracy`: `0.9865`
- **RAG Retrieval (hash fallback over synthetic corpus):** `precision_at_k`: `0.3333`, `recall_at_k`: `1.0`, `mrr`: `1.0`
- **RAG Grounding & Injection Security:** `faithfulness`: `1.0`, `citation_correctness`: `1.0`, `unsupported_claim_rate`: `0.0`, `injection_block_rate`: `1.0`, `document_injection_sanitized`: `true`
- **Relationship Intelligence (`3` cases):** `precision`: `1.0`, `recall`: `1.0`, `f1`: `1.0`
- **Anomaly Detection:** `precision`: `1.0`, `recall`: `1.0`, `false_positive_rate`: `0.0`

### B. Real OCR & Real Hybrid PDF Benchmark (Tesseract `5.5.3` + PyMuPDF `2.2`)
Real execution against actual image/PDF binaries (**NOT** synthetic string comparisons):

| Fixture | Kind | Real Observed Metrics |
|---|---|---|
| `scripts/test_invoice.png` | Real Clean PNG OCR | `status: "extracted"`, **`token_recall: 0.8333`**, **`character_accuracy: 0.2105`** |
| `generated_poor_quality_scan.png` | Degraded Blurred Low-Contrast PNG OCR | `status: "extracted"`, **`token_recall: 0.7143`**, **`character_accuracy: 0.5217`** |
| `generated_multipage_hybrid.pdf` | 2-Page PDF (Page 1 text + Page 2 scanned image) | `pages_total: 2`, `methods: ["embedded_pdf_text", "ocr"]`, **`page2_token_recall: 1.0`** |

**Analysis:** Hybrid embedded+OCR routing detects sparse PDF pages cleanly (`["embedded_pdf_text", "ocr"]`), while degraded scan OCR exhibits real character/token noise (`0.7143` token recall), confirming the need for grayscale binarization/deskewing before calling Tesseract on noisy field scans.

### C. Real LLM (Groq API) & Production Embedding Verification
- **Groq API Live Evaluation:** `configured: false`, **`status: "not_evaluated_no_api_key"`**. Timeout, HTTP 429/503 error propagation, and invalid-JSON fallback behavior were verified via monkeypatched `GroqClient.chat_completion` in `test_phase5_audit_production_failclosed_background_and_eval` (`503` without secret leakage on RAG; sanitized fallback `error_message` on structured extraction).
- **Sentence Transformers Fail-Closed Guard:** Verified in `test_phase5_audit_production_failclosed_background_and_eval` that `PROOFCHAIN_ENV=production` rejects `hash` fallback and returns HTTP `503` cleanly when `sentence-transformers` is absent.
- **FAISS Fail-Closed Guard:** Verified that `VECTOR_STORE_TYPE=faiss` raises `503` cleanly when `faiss` is absent instead of silently using the local JSON store.
