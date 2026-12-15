# END-TO-END TEST REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Path exercised:** register → login → customer → purchase order → invoice → document upload/extract → payment → delivery → reports → investigations → reconciliation → audit → RAG → anomalies → summaries → evaluation → tenant isolation
- **Environment:** live backend `127.0.0.1:8000` on `ProofChainAI_Test`, static frontend `127.0.0.1:5500`, MCP `127.0.0.1:8765`
- **Dataset:** organization **118** `Predeploy E2E Org` (retained as evidence)
- **Verdict:** **PASS** for the core procure-to-pay chain and tenant isolation. One business-logic inconsistency (invoice payment status not updated) and one semantic check (reconciliation looks for a challan document) are documented, not hidden.

---

## 1. Test data created

| Entity | Reference | ID | Amount/Detail |
| --- | --- | --- | --- |
| Organization | Predeploy E2E Org (`predeploy-e2e-org`) | 118 | owner user 118 |
| Customer | Acme Steel Logistics | 97 | — |
| Purchase order | PO-E2E-1001 | 61 | INR 250 000 |
| Invoice | INV-E2E-2001 | 52 | INR 250 000, due 2026-12-31 |
| Document | e2e_invoice.pdf | 1 | 1 page, embedded text |
| Payment | PAY-E2E-3001 | 35 | INR 100 000, bank transfer |
| Delivery | DEL-E2E-4001 | 35 | 40 units |

Artifact: `e2e_artifacts/e2e_invoice.pdf` (generated for the test; contains invoice number, PO, customer, dates, description, total).

## 2. Step-by-step results

### 2.1 Registration and login (UI)

- Registered “Predeploy E2E Org”, owner account `e2e-predeploy-20261212@example.com`.
- Login returned `200`; dashboard loaded KPIs from `/reports/summary`.
- **PASS**

### 2.2 Customer creation (UI)

- Created `Acme Steel Logistics`; `201`; audit row `CREATE Customer 97`.
- A deliberately invalid customer id on the PO form produced `404`, surfaced to the user.
- **PASS**

### 2.3 Purchase order creation (UI)

- `PO-E2E-1001`; `201`; audit row `CREATE PurchaseOrder 61`.
- **PASS**

### 2.4 Invoice creation (UI)

- `INV-E2E-2001`; `201`; audit row `CREATE Invoice 52`.
- **PASS**

### 2.5 Document upload and extraction (UI)

- Uploaded `e2e_invoice.pdf`; `200`; stored under `uploads/org_118/<uuid>.pdf`; audit row `CREATE Evidence 1`.
- `POST /documents/1/extract` → `200`, 1 page, method `embedded_pdf_text`, confidence 1.0.
- UI message: “Extraction finished (1 page(s))”.
- `GET /documents/1/pages` → one page; `GET /documents/1/status` → `processing_status=processed`.
- **PASS**

> Note: a pre-migration API check showed `pages: []` and `mime_type: null` for document 1 because upload metadata was not persisted before `document_metadata` existed. After migration 002, new uploads persisted mime/size/sha256/page_count correctly (verified on `phase5-verify.pdf`, then deleted).

### 2.6 Payment (API)

```http
POST /payments/
{"invoice_id":52,"payment_reference":"PAY-E2E-3001","payment_date":"2026-12-05","amount":100000,"payment_method":"bank_transfer","status":"Received"}
```

- `201`, payment id 35; audit row `CREATE Payment 35` in the same transaction.
- Duplicate-reference protection exists (`400` if reused within the org).
- **PASS**

### 2.7 Delivery (API)

```http
POST /deliveries/
{"delivery_number":"DEL-E2E-4001","customer_id":97,"purchase_order_id":61,"delivery_date":"2026-12-06","quantity_delivered":40,"status":"Delivered"}
```

- `201`, delivery id 35; audit row `CREATE Delivery 35`.
- **PASS**

### 2.8 Financial roll-ups (API)

`GET /reports/summary`:

```json
{
  "total_customers": 1,
  "total_invoices": 1,
  "total_invoice_amount": 250000.0,
  "total_payments_received": 100000.0,
  "total_outstanding_amount": 150000.0,
  "overdue_invoices": 0,
  "pending_invoices": 0,
  "partially_paid_invoices": 0
}
```

- Amounts reconcile exactly (250 000 − 100 000 = 150 000).
- **PASS** for arithmetic.

`GET /investigations/`:

```json
[{
  "invoice_id": 52,
  "invoice_number": "INV-E2E-2001",
  "total_invoice_amount": "250000.00",
  "total_paid_amount": "100000.00",
  "outstanding_amount": "150000.00",
  "payment_status": "unpaid"
}]
```

- **FAIL (business logic, Medium):** `payment_status` is copied from `invoices.status`, which is never updated when a payment is posted. The same dashboard reports `partially_paid_invoices: 0` while the invoice is partially paid. Amounts are correct; the label is not.
- Documented as **K-4** in `KNOWN_ISSUES_AND_BLOCKERS.md`. Not changed during the audit because it changes business semantics and needs a defined status model.

### 2.9 Reconciliation (API)

```http
GET /reconciliation/delivery-challan/61
```

```json
{"detail":"No Delivery Challan is linked to this Purchase Order."}
```

- `404`. This endpoint looks for a **delivery-challan document** linked to the PO, not the `deliveries` row. The message is accurate; the delivery record exists but no challan document was uploaded.
- **PASS (semantics understood and documented).**

### 2.10 Evidence graph (API/UI)

```json
{"status":"success","total_relationships":0,"relationships":[]}
```

- Renders empty honestly. Relationship creation was not part of this scenario.
- **PASS (empty-state).**

### 2.11 Audit trail (API/UI)

- `GET /audit-logs/` returned **67** rows at the end of the chain.
- Create events observed for Customer 97, PurchaseOrder 61, Invoice 52, Evidence 1, Payment 35, Delivery 35, each with details and actor.
- **PASS**

### 2.12 RAG (UI/API)

- Index document 1 → 1 chunk; query “What is the total amount on invoice INV-E2E-2001?” → `grounded=true`, citation with `Total Amount: INR 250000.00`, similarity 0.546.
- **PASS** (see `AI_RAG_EVALUATION_REPORT.md`).

### 2.13 Anomalies, summaries, evaluation (API/UI)

- Anomaly scan → 1 explainable finding (PO 61 missing purchase_order/delivery_challan proof), reviewable.
- Evidence summary → draft with citations and “requires human review” label.
- Evaluation → 2 stored runs, `failed_cases: []`.
- **PASS**

### 2.14 Tenant isolation (live, two organizations)

A temporary second organization `Isolation Probe Org` (119) was created and removed after the test.

| Check | Tenant B result |
| --- | --- |
| `GET /customers/` | `200 []` |
| `GET /invoices/` | `200 []` |
| `GET /documents/1` | `404` |
| `GET /documents/1/download` | `404` |
| `DELETE /customers/97` | `404` |
| RAG query | `200`, `grounded=false`, 0 chunks |

**Result: `TENANT_ISOLATION_LIVE_PASS`.**

### 2.15 Cleanup

- Deleted probe documents 2 (`evil-traversal.pdf`), 3 (`e2e_invoice_again.pdf`), 4 (`dup-invoice.pdf`); kept document 1.
- Deleted viewer user 129 and isolation user/org 119 (after clearing dependent audit rows).
- Retained org 118 dataset as reproducible evidence.

## 3. What worked well

- The chain is coherent: each entity links to the previous one, and roll-ups reflect posted payments.
- Audit rows are written in the same transaction as each business write.
- Tenant filtering is consistent across REST, documents, RAG, and MCP.
- Errors are honest (`404` for missing links, `503` before migration, `403` for roles).
- UI shows real failures instead of fake data.

## 4. Defects / gaps discovered

| ID | Severity | Description | Status |
| --- | --- | --- | --- |
| K-4 | Medium | `invoices.status` is not updated when payments are posted, so `payment_status`/`partially_paid_invoices` are wrong | Documented, not fixed |
| K-5 | Low | Reconciliation 404 is correct but can confuse users who created a `deliveries` row; message should hint “upload a delivery challan document” | Documented |
| K-6 | Low | Document 1 metadata (`mime_type`, `sha256`, `page_count`) is null because it was uploaded before migration 002; new uploads are correct | Environment artifact |
| S-1 | Low/Medium | REST document responses expose absolute `file_path` | Documented, not fixed |
| S-2 | Medium | No pagination on list endpoints | Documented |

## 5. Reproduction

```powershell
# backend (test DB)
$env:PROOFCHAIN_DB_NAME='ProofChainAI_Test'
$env:PROOFCHAIN_DB_SERVER='localhost'
$env:PROOFCHAIN_JWT_SECRET='<32+ char secret>'
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# frontend
cd frontend
python -m http.server 5500
```

Then use the UI or the probe scripts (`e2e_finish.py`, `functional_api_check.py`, `phase5_live_check.py` in the temp probe directory) with the owner account.

**Conclusion:** the end-to-end business flow is implemented and works with real persistence, auditing, and tenant isolation. The one Medium defect is a status-derivation gap, not a data-corruption issue. **E2E: PASS with documented business-logic gap.**
