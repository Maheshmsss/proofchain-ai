# ProofChain AI — Phase 5 AI & Evidence Intelligence Architecture

## 1. End-to-End Pipeline

```text
Authenticated Upload (POST /documents/upload | /upload-batch)
  └─> Extension + MIME + Signature + Decompression + Malware Hook + SHA-256 Deduplication
  └─> Tenant Storage (UPLOAD_DIR/org_<id>/<uuid>.<ext>) + DocumentMetadata + DocumentProcessingRun
        │
        ▼ (POST /documents/{id}/extract | ?background=true | /retry)
Page-Preserving Extraction & OCR (PyMuPDF, python-docx/XML, openpyxl, Tesseract OCR)
  └─> ExtractedSection (organization_id, document_id, page_number, method, confidence)
        │
        ├──▶ Structured Extraction (POST /ai/extractions/{id})
        │      Deterministic Parsers -> Optional Groq LLM JSON -> Pydantic Validation
        │      -> StructuredExtraction (AI original vs user-confirmed, never auto-mutating records)
        │
        ├──▶ Evidence Relationship Intelligence (GET /evidence-graph/intelligent-suggestions)
        │      Exact Refs + Amounts + Vendors + Dates -> Candidate Match Scores
        │      -> Explicit User Accept/Reject -> EvidenceRelationship + AuditLog
        │
        ├──▶ RAG Indexing & Search (POST /ai/search/index/{id} & /query)
        │      Clean -> Chunk (CHUNK_SIZE/OVERLAP) -> SentenceTransformers / 384-d Fallback
        │      -> Tenant Vector Store (org_<id>/ vectors.npy + metadata.json + optional FAISS)
        │      -> Injection-Guarded Context -> Groq LLM -> Answer + Verified Citations
        │
        ├──▶ Grounded Summaries & Findings (POST /ai/summaries/...)
        │      Verified DB Facts + Untrusted Document Context -> Groq LLM / Grounded Synthesis
        │      -> AISummary (versioned, approval-protected)
        │
        └──▶ Deterministic Anomaly Detection (POST /ai/anomalies/scan)
               Rule Engine across Invoices/POs/Payments/Deliveries/Evidence
               -> Deduplicated AnomalyFinding (open/resolved/dismissed, non-accusatory)
```

## 2. Multi-Tenant & Security Boundaries

- **Storage Isolation:** Uploaded files live under `UPLOAD_DIR/org_<id>/` and vector stores under `VECTOR_STORE_PATH/org_<id>/`.
- **Query & Vector Filtering:** Every ORM query and vector search enforces `organization_id == current_user.organization_id` and re-verifies authorized `Evidence` rows before returning citations.
- **Prompt-Injection Defense:** Document text is sanitized (`sanitize_untrusted_text`) and wrapped in `<untrusted_evidence>` boundaries; unsafe query patterns attempting cross-tenant access or prompt extraction are refused.
- **Human-in-the-Loop:** AI outputs (`StructuredExtraction`, `EvidenceRelationship` suggestions, `AISummary`, `AnomalyFinding`) never overwrite `customers`, `purchase_orders`, `invoices`, `payments`, or `deliveries`.
- **Rate Limiting:** Expensive AI endpoints enforce per-user/IP rate limits via the shared Redis/memory store (`PROOFCHAIN_AI_RATE_LIMIT_PER_MINUTE`).
