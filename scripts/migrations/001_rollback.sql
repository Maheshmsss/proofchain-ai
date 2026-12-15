-- ============================================================================
-- ProofChain AI — Rollback for Migration 001 (DRAFT / UNAPPROVED)
-- WARNING: Restoring global single-column uniqueness will FAIL if two or more
--          organizations have created identical document numbers after migration.
-- ============================================================================

SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.uq_invoices_org_number', N'UQ') IS NOT NULL
    ALTER TABLE dbo.invoices DROP CONSTRAINT uq_invoices_org_number;
IF OBJECT_ID(N'dbo.uq_purchase_orders_org_number', N'UQ') IS NOT NULL
    ALTER TABLE dbo.purchase_orders DROP CONSTRAINT uq_purchase_orders_org_number;
IF OBJECT_ID(N'dbo.uq_deliveries_org_number', N'UQ') IS NOT NULL
    ALTER TABLE dbo.deliveries DROP CONSTRAINT uq_deliveries_org_number;
IF OBJECT_ID(N'dbo.uq_payments_org_reference', N'UQ') IS NOT NULL
    ALTER TABLE dbo.payments DROP CONSTRAINT uq_payments_org_reference;

-- Pre-check before restoring global uniqueness
IF EXISTS (SELECT 1 FROM dbo.invoices GROUP BY invoice_number HAVING COUNT(*) > 1)
OR EXISTS (SELECT 1 FROM dbo.purchase_orders GROUP BY po_number HAVING COUNT(*) > 1)
OR EXISTS (SELECT 1 FROM dbo.deliveries GROUP BY delivery_number HAVING COUNT(*) > 1)
OR EXISTS (SELECT 1 FROM dbo.payments GROUP BY payment_reference HAVING COUNT(*) > 1)
BEGIN
    THROW 50003, 'Cannot restore global unique constraints because cross-tenant duplicate numbers exist.', 1;
END;

ALTER TABLE dbo.invoices ADD CONSTRAINT uq_invoices_invoice_number UNIQUE (invoice_number);
ALTER TABLE dbo.purchase_orders ADD CONSTRAINT uq_purchase_orders_po_number UNIQUE (po_number);
ALTER TABLE dbo.deliveries ADD CONSTRAINT uq_deliveries_delivery_number UNIQUE (delivery_number);
ALTER TABLE dbo.payments ADD CONSTRAINT uq_payments_payment_reference UNIQUE (payment_reference);

-- Drop non-unique tenant indexes that reference organization_id before altering nullability
DECLARE @drop_idx NVARCHAR(MAX) = N'';
SELECT @drop_idx = @drop_idx +
    N'DROP INDEX ' + QUOTENAME(i.name) + N' ON dbo.' + QUOTENAME(t.name) + N';' + CHAR(10)
FROM sys.indexes i
JOIN sys.tables t ON i.object_id = t.object_id
JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id
JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
WHERE t.name IN (
    N'customers', N'purchase_orders', N'invoices', N'deliveries', N'payments', N'evidence', N'evidence_relationships'
) AND c.name = N'organization_id' AND i.is_primary_key = 0 AND i.is_unique_constraint = 0;
IF LEN(@drop_idx) > 0 EXEC sp_executesql @drop_idx;

-- Make organization_id nullable again (preserves existing data)
ALTER TABLE dbo.customers ALTER COLUMN organization_id INT NULL;
ALTER TABLE dbo.purchase_orders ALTER COLUMN organization_id INT NULL;
ALTER TABLE dbo.invoices ALTER COLUMN organization_id INT NULL;
ALTER TABLE dbo.deliveries ALTER COLUMN organization_id INT NULL;
ALTER TABLE dbo.payments ALTER COLUMN organization_id INT NULL;
ALTER TABLE dbo.evidence ALTER COLUMN organization_id INT NULL;
ALTER TABLE dbo.evidence_relationships ALTER COLUMN organization_id INT NULL;

COMMIT TRANSACTION;
