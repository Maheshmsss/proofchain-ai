# PERFORMANCE TEST REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Environment:** local loopback, Windows 10 Pro, single uvicorn worker, `ProofChainAI_Test` (small dataset), Python 3.14
- **Client:** `httpx` 0.29.0 with connection reuse, sequential/concurrent loops after warm-up
- **Scope:** smoke latency/throughput, not capacity planning. **No sustained soak, no CPU/memory profiling, no multi-worker run.**
- **Verdict:** latency is reasonable for a local pilot. The AI rate limiter (20/min) dominates RAG throughput by design. No performance blocker was found; production sizing remains unmeasured.

---

## 1. Method

1. Start backend (test DB) and let it warm up with several requests.
2. Measure a liveness endpoint (`/health`, no DB) to isolate framework overhead.
3. Measure an authenticated SQL Server-backed list endpoint (`GET /customers/`) to include JWT validation + DB round trip.
4. Measure RAG query latency, noting that the AI limiter will reject most requests at this concurrency.

Latencies are wall-clock per request; throughput is completed requests ÷ elapsed time.

## 2. Results

### `/health` — framework overhead (no DB)

| Concurrency | p50 | p95 | Throughput |
| --- | --- | --- | --- |
| 1 (sequential) | **3.31 ms** | — | ~300 req/s |
| 5 | **7.65 ms** | 11.73 ms | **605 req/s** |
| 10 | **14.22 ms** | 32.80 ms | **573 req/s** |

### `GET /customers/` — JWT + SQL Server

| Concurrency | p50 | p95 | Throughput |
| --- | --- | --- | --- |
| 5 | **49.1 ms** | **67.3 ms** | **95.6 req/s** |

The jump from ~3 ms to ~49 ms is the expected cost of JWT verification, a pooled pyodbc connection, and the ORM query. With the default pool (`pool_size=5`, `max_overflow=10`, `pool_recycle=1800`, `pool_timeout=30`), no pool exhaustion was observed at concurrency 5.

### RAG query — embedding + retrieval

| Concurrency | p50 | p95 | Notes |
| --- | --- | --- | --- |
| 3 | **45.8 ms** | 57.8 ms | 12 requests attempted; **10 returned `429`** from the 20/min AI limiter; 2 succeeded |

The limiter is per IP+account and is working as designed. The 45.8 ms figure reflects the two successful hash-embedding queries; it is **not** representative of `sentence-transformers` inference, which will be materially slower.

## 3. Application startup

```powershell
Measure-Command { python -c "import backend.main" }
# ~2.44 s (cold import on this host)
```

Acceptable for a single-process dev start. No lazy-import optimisation was attempted.

## 4. Observed bottlenecks and limits

| Area | Observation | Impact |
| --- | --- | --- |
| Database round trips | `/customers/` ~49 ms p50 on loopback | WAN/remote SQL Server will multiply this; connection pooling helps |
| Unbounded list endpoints | lists return all rows; no pagination | Response time/memory grow linearly with tenant size |
| AI limiter | 20/min per IP+account; 10/12 RAG requests got 429 | Correct protection, but throughput tests must use distinct accounts or wait |
| Single worker | all tests used one uvicorn process | CPU-bound OCR/embedding will block the event loop if not offloaded |
| Hash fallback embeddings | fast but not semantic | Real model latency is unmeasured |
| OCR | Tesseract subprocess per page | Large scanned PDFs will be slow; timeout is 120 s |
| Audit writes | one row per mutation in the same transaction | Adds a small fixed cost per write; acceptable |

## 5. What was not tested

- Multi-worker / multi-process throughput and shared Redis behaviour.
- Sustained load (minutes to hours), memory growth, connection leaks.
- Concurrent document uploads / OCR / extraction.
- Large PDFs (hundreds of pages), large tenants (thousands of rows).
- Real embedding inference and FAISS search.
- TLS termination and reverse-proxy overhead.
- Front-end rendering performance with large tables.

## 6. Recommendations

1. Add `limit`/`offset` pagination to list endpoints (see S-2) and paginate the UI.
2. Run a proper load test (k6/Locust) against a staging deployment with representative data and multiple workers.
3. Offload OCR/embedding to a worker/thread pool so requests do not block the event loop.
4. Measure with `sentence-transformers` and FAISS installed before sizing AI workers.
5. Instrument `/health`, `/ready`, DB latency and AI latency with metrics (Prometheus/OpenTelemetry) and alert on p95.
6. Tune the DB pool for the real worker count; do not exceed SQL Server connection limits.
7. Set `PROOFCHAIN_REDIS_URL` so rate limits/revocations are shared and correct across workers.

**Conclusion:** the smoke results show a healthy baseline (single-digit ms framework overhead, ~50 ms DB-backed reads locally, ~96 req/s at concurrency 5). They are indicative only. Production capacity must be established with a staged load test and the real AI stack installed.
