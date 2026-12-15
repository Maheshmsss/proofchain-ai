# Database Migration Plan — Tasks 2 & 3 (Reviewed Design, Not Executed)

> **Status:** Drafted for review. No DDL or data updates have been executed against `ProofChainAI` or `ProofChainAI_Test`.

## 1. Inspected Live State (Read-Only)

### `ProofChainAI` (Main Application Database)
Read-only inspection confirmed **8 legacy business/audit tables** and **0 authentication tables**:
- `customers` (2 rows), `purchase_orders` (5 rows), `invoices` (3 rows), `deliveries` (2 rows), `payments` (2 rows), `evidence` (12 rows), `evidence_relationships` (6 rows), `audit_logs` (34 rows).
- `organizations`, `users`, `organization_memberships` do **not** exist yet.
- None of the 8 tables have an `organization_id` column yet.
- Global single-column `UNIQUE` constraints currently exist on:
  - `invoices.invoice_number` (`UQ__invoices__8081A63AF09FFE72`)
  - `purchase_orders.po_number` (`UQ__purchase__11307549B523ED87`)
  - `deliveries.delivery_number` (`UQ__deliveri__1AD5415D45B09DD7`)
  - `payments.payment_reference` (`UQ__payments__39A67FB2A4ECE7D1`)

### `ProofChainAI_Test` (Dedicated Test Database)
- All 11 tables exist (`organizations`, `users`, `organization_memberships`, plus the 8 business/audit tables with nullable `organization_id`).
- Global single-column `UNIQUE` constraints (`UQ__*`) still exist on `invoices.invoice_number`, `purchase_orders.po_number`, `deliveries.delivery_number`, and `payments.payment_reference`.

## 2. Migration Risks & Controls

1. **Legacy `NULL` `organization_id` rows:** Adding `UNIQUE (organization_id, <number>)` while `organization_id` is `NULL` fails if two legacy `NULL` rows share the same number, and leaves legacy rows invisible to tenant-filtered queries. **Control:** Explicit human-reviewed ownership mapping before `NOT NULL` enforcement; migration script aborts (`THROW 50001`) if any business `NULL` row remains.
2. **Orphaned foreign keys / cross-tenant links:** Backfilling customers to Org A while leaving linked invoices/deliveries/payments in Org B (or pointing to non-existent `organization_id`) breaks tenant isolation and FK constraints. **Control:** Verify parent-child ownership consistency (`invoice.organization_id == customer.organization_id == po.organization_id`, `payment.organization_id == invoice.organization_id`, `delivery.organization_id == po.organization_id`, `evidence_relationships.organization_id == source.organization_id == target.organization_id`) before committing.
3. **Auto-generated `UQ__*` constraint names:** SQL Server names inline `UNIQUE` constraints uniquely per database. **Control:** [001_multi_tenant_ownership_and_uniqueness.sql](./scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql) queries `sys.key_constraints` dynamically instead of hardcoding constraint names.
4. **Irreversible rollback once cross-tenant duplicates exist:** After composite uniqueness is live, if Org A and Org B both create `INV-001`, rolling back to global uniqueness fails. **Control:** [001_rollback.sql](./scripts/migrations/001_rollback.sql) explicitly checks for cross-tenant duplicates (`THROW 50003`) before attempting rollback; full database backup before migration remains mandatory.
5. **Audit log `organization_id`:** Keep `audit_logs.organization_id` nullable so unknown-email `login_failed` security events can be recorded without fabricating a tenant ID, while business/auth-success events always store `organization_id`.

## 3. Staged Execution Procedure (Upon Explicit Approval)

1. Take and verify a full backup of `ProofChainAI`.
2. Run read-only preflight inspection:
   ```powershell
   venv\Scripts\python.exe scripts\inspect_migration_readiness.py
   ```
3. Obtain explicit business sign-off on the ownership mapping for the 2 customers and linked POs/invoices/deliveries/payments/evidence/audit logs in `ProofChainAI`.
4. Test [001_multi_tenant_ownership_and_uniqueness.sql](./scripts/migrations/001_multi_tenant_ownership_and_uniqueness.sql) on a restored copy of `ProofChainAI` and `ProofChainAI_Test`.
5. Update ORM models (`invoice.py`, `purchase_order.py`, `delivery.py`, `payment.py`, and `nullable=False` on `organization_id` in business models) **in lockstep** with executing the approved migration.
6. Run the full pytest suite including cross-tenant duplicate document-number tests (`Org A INV-001` + `Org B INV-001`).
