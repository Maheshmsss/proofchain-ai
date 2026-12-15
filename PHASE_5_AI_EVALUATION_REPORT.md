# ProofChain AI — Phase 5 AI Evaluation Report

**Evaluated At:** `2026-12-11T18:13:18.662817+00:00`  
**Dataset:** `synthetic-phase5-v1.0` ([dataset.json](./backend/app/evaluation/dataset.json))  
**LLM Configured Model:** `llama-3.3-70b-versatile` (offline deterministic paths evaluated)  
**Embedding Provider:** `hash-fallback:sentence-transformers/all-MiniLM-L6-v2` (384-d)

## Metrics

| Stage | Metric | Value | Notes |
|---|---|---|---|
| Structured Extraction | Precision / Recall / F1 | **1.0 / 1.0 / 1.0** | 4 synthetic cases (Invoice, PO, Payment, Delivery) |
| OCR | Character Accuracy | **1.0** | 2 synthetic OCR ground-truth cases |
| RAG Retrieval (`k=3`) | Precision@K / Recall@K / MRR | **0.3333 / 1.0 / 1.0** | 1 relevant doc per query across `k=3` yields max P@3 = 0.3333; MRR = 1.0 |
| RAG Generation | Faithfulness / Citation Correctness | **1.0 / 1.0** | Grounded retrieval & unanswerable query rejection |
| RAG Generation | Unsupported Claim Rate | **0.0** | Unanswerable synthetic query produced 0 false hits |
| Anomaly Detection | Precision / Recall / FPR | **1.0 / 1.0 / 0.0** | 3 synthetic deterministic cases |

## Failed Cases
- None (`[]`).

## Recommendations
- Install `sentence-transformers` (`sentence-transformers/all-MiniLM-L6-v2`) and configure `PROOFCHAIN_EMBEDDING_BACKEND=sentence_transformers` for neural semantic retrieval in production.
- Expand `dataset.json` with domain-approved multi-page, scanned, and noisy fixtures before production sign-off.
