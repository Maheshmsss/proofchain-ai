# DATABASE SAFETY REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Databases present on `localhost` (SQL Server 2025, 17.0.1165.4):** `ProofChainAI` (production), `ProofChainAI_Test` (isolated test)
- **Production database policy applied:** `ProofChainAI` was **not queried, not counted, not written, not migrated**. Only its existence in `sys.databases` was observed during environment discovery.
- **All database-backed verification in this audit ran against `ProofChainAI_Test`.**
- **Verdict:** **Production database was not touched; test database was migrated with the reviewed Phase 5 script (002) only.** Production migration is an open deployment blocker.

---

## 1. How isolation was enforced

Every DB-backed command in this audit was run with explicit overrides:

```powershell
$env:PROOFCHAIN_DB_NAME='ProofChainAI_Test'
$env:PROOFCHAIN_DB_SERVER='localhost'
```

The backend was started with the same values. The code default in `backend/app/database/session.py` points `PROOFCHAIN_DB_NAME` at `ProofChainAI`, and there is **no `.env`** in the repository (only `.env.example`), so the override was mandatory and was applied everywhere.

Additional guard observed in the test harness: SQL Server integration tests refuse to run unless `PROOFCHAIN_TEST_DB_NAME`/`PROOFCHAIN_RUN_SQLSERVER_ROLLBACK_TESTS` is set, and the name must contain `test`/`integration`.

## 2. Table inventory — before and after

### Before this audit (test DB)

11 base tables:

`audit_logs`, `customers`, `deliveries`, `evidence`, `evidence_relationships`, `invoices`, `organization_memberships`, `organizations`, `payments`, `purchase_orders`, `users`

### After applying `scripts/migrations/002_phase5_evidence_intelligence.sql` **to the test DB only**

19 base tables — the following 8 were created:

| Table | Purpose |
| --- | --- |
| `document_metadata` | SHA-256 dedupe, MIME/size, lifecycle, page count |
| `document_processing_runs` | Per-document processing attempts/status |
| `extracted_sections` | Page/section-level extracted text |
| `structured_extractions` | Structured invoice/PO fields + confidence |
| `document_chunks` | RAG chunk text/hash/embedding metadata |
| `ai_summaries` | AI-generated draft summaries + review state |
| `anomaly_findings` | Explainable anomaly findings + review state |
| `ai_evaluation_runs` | Evaluation run metric snapshots |

All 8 were created inside a single transaction guarded by `SET XACT_ABORT ON` and `IF OBJECT_ID(...) IS NULL`, so re-running is idempotent. `scripts/migrations/002_rollback.sql` (757 bytes) exists and was **not** executed because the migration is still wanted in the test DB for verification.

### Production database

**Unchanged and un-inspected.** Migrations 001 and 002 have **not** been applied to `ProofChainAI` by this audit.

## 3. Migration 001 readiness findings

`scripts/inspect_migration_readiness.py` was run against `ProofChainAI_Test`:

| Check | Result |
| --- | --- |
| Auth tables (`organizations`, `users`, `organization_memberships`) | present |
| `organization_id` columns on business tables | present but **nullable** on all 8 tables (`nullable=True`) |
| Null ownership rows (customers/POs/invoices/deliveries/payments/evidence/relationships) | `0` in every table |
| Invalid organization references | `0` |
| `audit_logs` rows with null `organization_id` | **24** (legacy/system rows) |
| `invoices.invoice_number` unique constraint | present but **global** (`UQ__invoices__…`) |
| `deliveries.delivery_number` unique constraint | present but **global** (`UQ__deliveri__…`) |
| `evidence_relationships` uniqueness | `uq_evidence_relationship` over source/target/type |

**Implication:** Migration 001 is required in production to (a) make ownership `NOT NULL`, (b) replace global document-number uniqueness with tenant-scoped uniqueness `(organization_id, number)`, and (c) add the organization foreign keys/indexes. Running 002 without 001 is technically possible (002 only creates new tables) but should not be done: the Phase 5 tables reference `organizations(id)` and expect the ownership model from 001.

The readiness script showed **zero** orphan/null rows in business tables in the test DB, which is encouraging, but production has not been measured. A pre-migration production query (read-only, count of null/invalid ownership) is a required deploy step.

## 4. Migration execution record

Command (probe script outside the repo, connection string built for `ProofChainAI_Test`):

```powershell
.\venv\Scripts\python.exe C:\Users\USER\AppData\Local\Temp\opencode\apply_002_test_db.py
```

Result:

```text
PHASE5_TABLES ['ai_evaluation_runs', 'ai_summaries', 'anomaly_findings', 'document_chunks',
'document_metadata', 'document_processing_runs', 'extracted_sections', 'structured_extractions']
```

Verification after migration:

- `POST /ai/anomalies/scan` changed from `503` (“Phase 5 anomaly_findings table is not migrated yet. Apply Migration 002 first.”) to `200` with a real finding.
- Duplicate upload changed from `200` (silently allowed) to `409 Duplicate document already uploaded (document_id=4)`.
- Full test suite after migration: **50 passed**.

## 5. Data written during the audit (test DB only)

| Object | Value |
| --- | --- |
| Organization | `Predeploy E2E Org` (id 118, slug `predeploy-e2e-org`) |
| User | `e2e-predeploy-20261212@example.com` (id 118, owner) |
| Customer | `Acme Steel Logistics` (id 97) |
| Purchase order | `PO-E2E-1001` (id 61) |
| Invoice | `INV-E2E-2001` (id 52, INR 250 000) |
| Payment | `PAY-E2E-3001` (id 35, INR 100 000) |
| Delivery | `DEL-E2E-4001` (id 35, 40 units) |
| Document | `e2e_invoice.pdf` (evidence id 1) |
| Audit rows | 67 total at end of E2E chain |

Synthetic probe artifacts (`evil-traversal.pdf`, `e2e_invoice_again.pdf`, `dup-invoice.pdf`, the viewer user 129, isolation org 119 and its user) were **deleted** afterwards. The E2E org 118 dataset was intentionally kept as reproducible evidence.

## 6. Transaction and rollback behaviour

- SQL Server integration tests run in rollback-only fixtures against `ProofChainAI_Test`; no committed test residue from `test_sqlserver_crud.py`.
- The business write paths call `create_audit_log(...)` and `db.commit()` in the same transaction as the entity write (verified by reading `backend/app/api/routes/*.py` and by observing audit rows immediately after API calls).
- Payment creation validates that the invoice belongs to the caller’s organization before insert (`Invoice.organization_id == current_user.organization_id`), and rejects duplicate `payment_reference` within the organization.
- The payment insert does **not** update `invoices.status` (see `KNOWN_ISSUES_AND_BLOCKERS.md`, issue K-4). That is a business-logic gap, not a data-safety gap: the payment row and audit row commit together.

## 7. Backup and migration prerequisites for production

1. **Full backup** (`COPY_ONLY`) of `ProofChainAI` plus transaction-log backup; verify restore on a separate instance.
2. Run the read-only ownership audit (null/invalid `organization_id` counts) and remediate before 001.
3. Apply `001_multi_tenant_ownership_and_uniqueness.sql` in a maintenance window; keep `001_rollback.sql` ready.
4. Apply `002_phase5_evidence_intelligence.sql`; keep `002_rollback.sql` ready.
5. Re-run `scripts/inspect_migration_readiness.py` and confirm 19 tables, non-null ownership, tenant-scoped uniqueness.
6. `scripts/create_tables.py` must **not** be used as a substitute for the reviewed migrations; it is a development helper and would not reproduce the reviewed constraints.

## 8. Residual database risks

| Risk | Severity | Note |
| --- | --- | --- |
| Production has not been migrated | **Blocker** | Phase 5 endpoints return 503 until 002 is applied |
| Production ownership nullability/uniqueness not measured | High | 001 must be validated against real data first |
| 24 legacy audit rows with null `organization_id` in test DB | Low | Audit queries are tenant-filtered; legacy rows are invisible to tenants |
| No automated migration runner (no Alembic) | Medium | Migrations are manual SQL; deployment must be scripted and reviewed |
| Test DB and production share the same SQL Server instance | Medium | A copy-paste connection-string error could hit production; use separate credentials/instance in production |

**Conclusion:** database safety was preserved. The only schema change made anywhere was the reviewed 002 migration applied to `ProofChainAI_Test`. Production schema remains at its pre-audit state.
