# ProofChain AI — Phase 5 Setup & Deployment Guide

## 1. Environment Variables (`.env`)

Configure from [.env.example](./.env.example) (never commit `.env` or real keys):

- **Core / Database:** `PROOFCHAIN_ENV`, `PROOFCHAIN_DB_SERVER`, `PROOFCHAIN_DB_NAME`, `PROOFCHAIN_DB_DRIVER`, `PROOFCHAIN_DB_ENCRYPT=yes`, `PROOFCHAIN_DB_TRUST_SERVER_CERTIFICATE=false` (production).
- **Security / Redis:** `PROOFCHAIN_JWT_SECRET` (cryptographically random >= 32 chars), `PROOFCHAIN_REDIS_URL` (required in production), `PROOFCHAIN_ALLOWED_ORIGINS`, `PROOFCHAIN_FORCE_HTTPS=true`, `PROOFCHAIN_ENABLE_DOCS=false`, `PROOFCHAIN_COOKIE_SECURE=true`.
- **Groq LLM:** `GROQ_API_KEY`, `GROQ_MODEL=llama-3.3-70b-versatile`, `AI_REQUEST_TIMEOUT=30`, `AI_MAX_TOKENS=1200`.
- **Embeddings & Vector Store:** `EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2`, `PROOFCHAIN_EMBEDDING_BACKEND=auto` (set `sentence_transformers` in production once installed), `PROOFCHAIN_EMBEDDING_DIM=384`, `VECTOR_STORE_TYPE=auto`, `VECTOR_STORE_PATH=data/vectors`, `CHUNK_SIZE=900`, `CHUNK_OVERLAP=120`, `TOP_K=5`.
- **OCR & Processing:** `OCR_ENGINE=tesseract`, `PROOFCHAIN_OCR_TIMEOUT=30`, `DOCUMENT_PROCESSING_TIMEOUT=120`, `PROOFCHAIN_MAX_UPLOAD_SIZE=10485760`, `PROOFCHAIN_MALWARE_SCANNER=disabled` (or `clamav`).

## 2. Running Locally

```powershell
# Backend
venv\Scripts\python.exe -m uvicorn backend.main:app --reload

# Frontend (separate terminal)
python -m http.server 5500 --directory frontend
```

## 3. Running Tests

```powershell
$env:PROOFCHAIN_TEST_DB_NAME="ProofChainAI_Test"
$env:PROOFCHAIN_TEST_DB_SERVER="localhost"
$env:PROOFCHAIN_TEST_DB_DRIVER="ODBC Driver 18 for SQL Server"
$env:PROOFCHAIN_TEST_DB_TRUSTED_CONNECTION="yes"
venv\Scripts\python.exe -m pytest backend/tests -v -p no:cacheprovider
```
