# ProofChain AI — Database Migration Review (`001` & `002`)

**Audit Date:** 2026-12-11  
**Reviewed Scripts:**
- `scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql` & `scripts/migrations/001_rollback.sql`
- `scripts/migrations/002_phase5_evidence_intelligence.sql` & `scripts/migrations/002_rollback.sql`
- Read-only inspection tool: `scripts/inspect_migration_readiness.py`

**Strict Rule Confirmation:** **Zero DDL or DML changes were persisted on `ProofChainAI` or `ProofChainAI_Test`.** All SQL validation ran inside an explicitly rolled-back pyodbc transaction on `ProofChainAI_Test`.

---

## 1. Current Database State (Verified Directly)

### A. Main Database (`ProofChainAI` @ `localhost`)
Output from `venv\Scripts\python.exe scripts/inspect_migration_readiness.py`:
- **Auth tables:** `organizations` = `MISSING`, `users` = `MISSING`, `organization_memberships` = `MISSING`.
- **Legacy business & audit tables (`organization_id` column = `MISSING` on all 8):**
  - `customers`: `2` rows
  - `purchase_orders`: `5` rows
  - `invoices`: `3` rows
  - `deliveries`: `2` rows
  - `payments`: `2` rows
  - `evidence`: `12` rows
  - `evidence_relationships`: `6` rows
  - `audit_logs`: `34` rows
- **Global single-column unique constraints (`UQ__*`):**
  - `invoices.invoice_number` (`UQ__invoices__8081A63AF09FFE72`)
  - `purchase_orders.po_number` (`UQ__purchase__11307549B523ED87`)
  - `deliveries.delivery_number` (`UQ__deliveri__1AD5415D45B09DD7`)
  - `payments.payment_reference` (`UQ__payments__39A67FB2A4ECE7D1`)
- **Cross-tenant / global duplicates currently present:** `0` duplicates on all four document number columns.

### B. Dedicated Test Database (`ProofChainAI_Test` @ `localhost`)
- Contains all `11` Phase 4 tables (`audit_logs`, `customers`, `deliveries`, `evidence`, `evidence_relationships`, `invoices`, `organization_memberships`, `organizations`, `payments`, `purchase_orders`, `users`), each with `0` rows after full test & migration dry-run execution.

---

## 2. Migration Audit Findings & Fixes Applied

| Severity | Finding | Action Taken / Status |
|---|---|---|
| **CRITICAL (FIXED)** | `002_rollback.sql` dropped only `dbo.document_metadata`, leaving 7 of 8 Phase 5 tables intact (`document_processing_runs`, `extracted_sections`, `structured_extractions`, `document_chunks`, `ai_summaries`, `anomaly_findings`, `ai_evaluation_runs`). | **FIXED:** Updated `002_rollback.sql` to transactionally drop all 8 Phase 5 tables safely. |
| **CRITICAL (FIXED)** | `001_rollback.sql` executed `ALTER COLUMN organization_id INT NULL` without dropping tenant indexes referencing `organization_id`, which fails in SQL Server. | **FIXED:** Added dynamic drop of non-unique `organization_id` indexes prior to altering nullability back to `NULL`. |
| **HIGH (FIXED)** | `001_multi_tenant_ownership_and_uniqueness.sql` originally placed `ALTER TABLE ... ADD organization_id` and `WHERE organization_id IS NULL` in the same SQL batch, causing SQL Server compile-time `Msg 207`. | **FIXED:** Converted Steps 2–5 to `EXEC sp_executesql`, and dynamically dropped/recreated dependent FKs and indexes around `ALTER COLUMN ... NOT NULL`. |
| **HIGH (FIXED)** | `002_phase5_evidence_intelligence.sql` previously lacked Foreign Keys (`dbo.organizations(id)`, `dbo.evidence(id)`) and tenant-scoped indexes inside an explicit transaction. | **FIXED:** Wrapped in `SET XACT_ABORT ON; BEGIN TRANSACTION; ... COMMIT TRANSACTION;` with FKs and composite `organization_id` indexes across all 8 Phase 5 tables. |
| **HIGH (OPEN — Operational)** | Running `001` directly on `ProofChainAI` will **intentionally abort at Step 3 (`THROW 50001`)** because 66 legacy rows exist without an `organization_id` backfill. | **By Design:** Operator must split prep + reviewed data backfill before Step 3 enforcement. |
| **MEDIUM (OPEN — Locking/Data)** | `001_rollback.sql` throws `50003` if post-migration tenants created colliding numbers (e.g., two orgs with `INV-001`), and `002_rollback.sql` is destructive (drops Phase 5 tables). | Backup database (`BACKUP DATABASE`) before either migration; resolve cross-tenant collisions before any `001` rollback. |
| **LOW (NOTE)** | `evidence_relationships` global constraint `uq_evidence_relationship` (`source_evidence_id`, `target_evidence_id`, `relationship_type`) remains global; acceptable since both `Evidence` FKs are same-org validated in app logic, though adding `organization_id` to `uq_evidence_relationship` could be considered later. | Documented; non-blocking. |

---

## 3. Rolled-Back Dry-Run Execution Evidence (`ProofChainAI_Test`)

Executed via pyodbc with `autocommit=False` and `conn.rollback()` on `ProofChainAI_Test`:
- `001_forward=OK`
- `002_forward=OK`
- `002_rollback=OK`
- `001_rollback=OK`
- `POST_TABLES`: Exact original `11` tables restored (`0` orphaned tables, `0` rows).

*(Note: Because `ProofChainAI_Test` already had Phase 4 tables/columns with 0 rows, Step 1 table creation and legacy row backfill of `001` remain to be tested on a cloned restore of `ProofChainAI` before production cutover.)*

---

## 4. Recommended Production Cutover Runbook (When Approved)

1. **Take & verify full backup** of `ProofChainAI` (`BACKUP DATABASE ProofChainAI ... WITH CHECKSUM`, plus test restore to a staging instance).
2. **Verify readiness on staging clone:** `venv\Scripts\python.exe scripts/inspect_migration_readiness.py`.
3. **Phase A (Schema Prep):** Run Steps 1 & 2 of `001` on the clone/maintenance window to create `organizations`, `users`, `organization_memberships` and nullable `organization_id` columns.
4. **Approved Backfill:** Insert the approved initial `organizations` row(s) and `admin`/`owner` `users` + `organization_memberships`, then update all 66 legacy rows across the 8 tables with explicit operator-reviewed `organization_id` values.
5. **Phase B (`001` Enforcement + `002`):** Run Steps 3–5 of `001` (verifies `0` NULLs and `0` orphans, sets `NOT NULL`, enforces FKs/indexes, switches global `UQ__*` to org-scoped composite `UNIQUE (organization_id, <number>)`), then execute `002_phase5_evidence_intelligence.sql`.
6. **Verify:** Re-run `scripts/inspect_migration_readiness.py` and application smoke checks.
