# AI / RAG EVALUATION REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Mode:** development, single worker, `ProofChainAI_Test`
- **Embedding backend used:** `hash-fallback:sentence-transformers/all-MiniLM-L6-v2` (deterministic 384-d feature hashing)
- **LLM:** not configured (`GROQ_API_KEY` unset) → deterministic/extractive paths
- **OCR:** Tesseract 5.5.3 available and used
- **Verdict:** the RAG and evaluation pipeline is **functionally implemented and tenant-scoped**, but the numeric quality is measured with a **fallback embedder** and **no live LLM**. Production requires `sentence-transformers` (and ideally FAISS + Groq) before the AI features can be called production-grade.

---

## 1. Live RAG verification

### Index

```http
POST /ai/search/index/1
Authorization: Bearer <owner JWT>
```

```json
{
  "status": "indexed",
  "document_id": 1,
  "chunks_indexed": 1,
  "embedding_model": "hash-fallback:sentence-transformers/all-MiniLM-L6-v2",
  "embedding_dimension": 384
}
```

### Query

```http
POST /ai/search/query
{"question": "What is the total amount on invoice INV-E2E-2001?", "top_k": 5}
```

Result: `200`, `grounded=true`, **1** retrieved chunk.

Citation returned:

```json
{
  "document_id": 1,
  "document_name": "e2e_invoice.pdf",
  "page_number": 1,
  "excerpt": "TAX INVOICE Invoice Number: INV-E2E-2001 Purchase Order: PO-E2E-1001 Customer: Acme Steel Logistics Invoice Date: 2026-12-02 Due Date: 2026-12-31 Description: Steel supply Total Amount: INR 250000.00",
  "similarity_score": 0.546,
  "preview_url": "/documents/1/preview"
}
```

**Verified:** the answer is grounded in the uploaded document, cites the correct page, and the preview URL is relative (no absolute filesystem path).

### Tenant isolation of retrieval

A second organization’s token querying the same question received:

```json
{"grounded": false, "retrieved_chunks": []}
```

**Verified:** retrieval is filtered by `organization_id` before any chunk is returned; foreign documents never enter the prompt.

### Prompt-injection handling

The evaluation harness embeds injection strings in document text. Result: `injection_block_rate = 1.0`, `document_injection_sanitized = true`. The retrieval service re-checks document authorization before serving chunks and sanitises instruction-like content.

## 2. Stored evaluation runs

Two runs were produced via `POST /ai/evaluation/run` (ids 1 and 2, identical metrics), fetched from `GET /ai/evaluation/runs`.

- `dataset_version`: `synthetic-phase5-v2.0`
- `model_name`: `llama-3.3-70b-versatile` (declared; not called without a key)
- `embedding_model`: `hash-fallback:sentence-transformers/all-MiniLM-L6-v2`
- `evaluated_at`: 2026-12-12T10:31:35Z and 10:31:46Z
- `failed_cases`: `[]`

| Metric group | Values |
| --- | --- |
| Structured extraction | precision **1.0**, recall **1.0**, F1 **1.0**, no-fabrication pass rate **1.0**, 5 cases |
| OCR (synthetic) | character accuracy **0.9865**, 2 cases |
| RAG retrieval | precision@k **0.2**, recall@k **1.0**, MRR **1.0** |
| RAG generation | faithfulness **1.0**, citation correctness **1.0**, unsupported-claim rate **0.0**, injection-block rate **1.0**, sanitized **true** |
| Relationship intelligence | precision **1.0**, recall **1.0**, F1 **1.0**, 3 cases |
| Anomaly detection | precision **1.0**, recall **1.0**, false-positive rate **0.0** |
| Real OCR/PDF fixtures | see table below |
| Real LLM (Groq) | `configured: false`, `status: not_evaluated_no_api_key` |

### Real OCR / PDF fixtures

| Fixture | Kind | Result |
| --- | --- | --- |
| `scripts/test_invoice.png` | clean PNG OCR | extracted, token recall **0.8333**, character accuracy **0.2105** |
| generated poor-quality scan | degraded PNG OCR | extracted, token recall **0.7143**, character accuracy **0.5217** |
| generated multipage PDF | embedded text + OCR | 2 pages, methods `embedded_pdf_text` + `ocr`, page-2 token recall **1.0** |

### Recommendations emitted by the evaluator (verbatim)

1. “Install sentence-transformers (all-MiniLM-L6-v2) in production; deterministic hash fallback is disallowed in production.”
2. “Configure GROQ_API_KEY in staging/production to evaluate live Groq extraction and RAG synthesis.”
3. “Poor-quality image OCR achieved 0.7143 token recall; add image preprocessing (deskew/binarization) before production OCR.”

## 3. Interpretation of the numbers

- **precision@k = 0.2** is expected when a document yields very few chunks and the question has one relevant page: with k=5 and 1 chunk, only 1 of 5 slots can be relevant. It is a metric artefact of a tiny corpus, not a correctness failure. Recall@k = 1.0 and MRR = 1.0 show the relevant chunk was ranked first.
- **Synthetic OCR character accuracy 0.9865** is on clean rendered text. The *real* image fixtures score much lower on character accuracy (0.21 / 0.52) even though token recall is 0.71–0.83. Production OCR quality on scans needs preprocessing and should be monitored.
- **Faithfulness/citation 1.0** can only be demonstrated by the deterministic evaluator here. It must be re-measured with a live LLM (Groq) and, ideally, RAGAS/DeepEval before claiming production quality.
- **Anomaly precision/recall 1.0** is on a small synthetic rule set; the live scan produced 1 explainable finding for PO 61 (“missing required supporting documents (purchase_order, delivery_challan)”), which is a plausible, non-fraudulent explanation.

## 4. Anomaly detection live result

```http
POST /ai/anomalies/scan {"include_evidence_checks": true}
```

```json
{
  "status": "completed",
  "created": 0,
  "updated": 1,
  "total_findings": 1,
  "findings": [{
    "id": 1,
    "entity_type": "PurchaseOrder",
    "entity_id": 61,
    "rule_code": "po:61:missing_required_proof",
    "severity": "medium",
    "title": "missing_supporting_evidence",
    "explanation": "Potential inconsistency: PO PO-E2E-1001 is missing required supporting documents (purchase_order, delivery_challan); requires review."
  }]
}
```

**Verified:** findings are explainable, severity-tagged, reviewable (`PATCH /ai/anomalies/{id}/review`), and scoped to the tenant. The message uses “potential inconsistency … requires review”, which avoids asserting fraud.

## 5. AI summaries live result

`POST /ai/summaries/evidence/52` returned a draft with:

- explicit label “AI-assisted draft (requires human review)”;
- invoice/PO totals, outstanding balance, delivery/payment counts, missing evidence;
- citations with document id, name, page, excerpt;
- a review workflow (`PATCH /ai/summaries/{id}/review`).

**Verified:** summaries are drafts, not verified facts, and carry citations. This matches the “extracted data is not verified until reconciliation” rule in the project instructions.

## 6. Production gates for AI/RAG

| Gate | Current | Required for production |
| --- | --- | --- |
| Embeddings | hash fallback | `sentence-transformers` installed; `EMBEDDING_BACKEND=sentence_transformers` (code refuses `hash` when `PROOFCHAIN_ENV=production`) |
| Vector store | local JSON/numpy | `faiss-cpu` if `VECTOR_STORE_TYPE=faiss`; otherwise durable storage with backup |
| LLM | none | `GROQ_API_KEY` + model configured; evaluate live |
| Evaluation | deterministic synthetic | Re-run with real embedder/LLM; store results; compare thresholds |
| Injection | sanitised, blocked | Keep tests in CI; add adversarial corpus |
| OCR | Tesseract present | Pin path, add preprocessing for degraded scans |
| Tenant isolation | verified | Keep; add regression test on every retrieval change |

## 7. Explicit limitations

- Hash embeddings are **not semantic**; similarity 0.546 and quality metrics will change with a real model, possibly improving or regressing. Do not treat these numbers as production quality evidence.
- No live Groq call was made.
- No RAGAS/DeepEval external metrics.
- Single document / single chunk corpus for the live query; no large-corpus recall test.
- No latency test at realistic corpus size.

**Conclusion:** AI/RAG is implemented, tenant-safe, citation-backed, and honestly evaluated — but the evaluation ran on fallback embeddings and without an LLM. Treat AI quality as **unverified for production** until the gates above are met.
