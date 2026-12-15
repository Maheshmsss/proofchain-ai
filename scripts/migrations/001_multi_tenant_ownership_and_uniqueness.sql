-- ============================================================================
-- ProofChain AI — Migration 001 (REVIEWED DRAFT — DO NOT RUN AUTOMATICALLY)
-- Purpose: Add/verify tenant ownership columns, foreign keys, indexes, and
--          organization-scoped composite unique constraints on SQL Server.
--
-- PREREQUISITES BEFORE RUNNING:
-- 1. Take and verify a full SQL Server backup of the target database.
-- 2. Run `python scripts/inspect_migration_readiness.py` and review outputs.
-- 3. Populate reviewed ownership backfill for legacy NULL rows before Step 4.
-- 4. Execute only after explicit operator approval.
-- ============================================================================

SET XACT_ABORT ON;
BEGIN TRANSACTION;

-- ----------------------------------------------------------------------------
-- Step 1: Create authentication & organization tables if missing
-- ----------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.organizations', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.organizations (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_organizations PRIMARY KEY,
        name NVARCHAR(150) NOT NULL,
        slug NVARCHAR(180) NOT NULL,
        created_at DATETIME2 NOT NULL CONSTRAINT DF_organizations_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_organizations_slug UNIQUE (slug)
    );
END;

IF OBJECT_ID(N'dbo.users', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.users (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_users PRIMARY KEY,
        email NVARCHAR(320) NOT NULL,
        full_name NVARCHAR(150) NOT NULL,
        password_hash NVARCHAR(512) NOT NULL,
        is_active INT NOT NULL CONSTRAINT DF_users_is_active DEFAULT 1,
        created_at DATETIME2 NOT NULL CONSTRAINT DF_users_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_users_email UNIQUE (email)
    );
END;

IF OBJECT_ID(N'dbo.organization_memberships', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.organization_memberships (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_organization_memberships PRIMARY KEY,
        organization_id INT NOT NULL,
        user_id INT NOT NULL,
        role NVARCHAR(20) NOT NULL CONSTRAINT DF_organization_memberships_role DEFAULT N'viewer',
        CONSTRAINT FK_memberships_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT FK_memberships_user FOREIGN KEY (user_id) REFERENCES dbo.users(id),
        CONSTRAINT UQ_organization_membership UNIQUE (organization_id, user_id),
        CONSTRAINT CK_membership_role CHECK (role IN ('owner', 'admin', 'analyst', 'viewer'))
    );
    CREATE INDEX ix_organization_memberships_org ON dbo.organization_memberships(organization_id);
    CREATE INDEX ix_organization_memberships_user ON dbo.organization_memberships(user_id);
END;

-- ----------------------------------------------------------------------------
-- Step 2: Add nullable organization_id columns if missing
-- ----------------------------------------------------------------------------
IF COL_LENGTH(N'dbo.customers', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.customers ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.purchase_orders', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.purchase_orders ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.invoices', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.invoices ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.deliveries', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.deliveries ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.payments', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.payments ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.evidence', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.evidence ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.evidence_relationships', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.evidence_relationships ADD organization_id INT NULL;';
IF COL_LENGTH(N'dbo.audit_logs', N'organization_id') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.audit_logs ADD organization_id INT NULL;';

-- ----------------------------------------------------------------------------
-- Step 3: Reviewed legacy ownership & referential integrity gates
-- (Dynamic SQL avoids compile-time Msg 207 errors on newly added columns.)
-- ----------------------------------------------------------------------------
DECLARE @gate_sql NVARCHAR(MAX) = N'
IF EXISTS (SELECT 1 FROM dbo.customers WHERE organization_id IS NULL)
OR EXISTS (SELECT 1 FROM dbo.purchase_orders WHERE organization_id IS NULL)
OR EXISTS (SELECT 1 FROM dbo.invoices WHERE organization_id IS NULL)
OR EXISTS (SELECT 1 FROM dbo.deliveries WHERE organization_id IS NULL)
OR EXISTS (SELECT 1 FROM dbo.payments WHERE organization_id IS NULL)
OR EXISTS (SELECT 1 FROM dbo.evidence WHERE organization_id IS NULL)
OR EXISTS (SELECT 1 FROM dbo.evidence_relationships WHERE organization_id IS NULL)
BEGIN
    THROW 50001, ''Legacy NULL organization_id rows exist. Apply reviewed ownership backfill before enforcing NOT NULL.'', 1;
END;

IF EXISTS (
    SELECT 1 FROM dbo.customers c LEFT JOIN dbo.organizations o ON o.id = c.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.purchase_orders p LEFT JOIN dbo.organizations o ON o.id = p.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.invoices i LEFT JOIN dbo.organizations o ON o.id = i.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.deliveries d LEFT JOIN dbo.organizations o ON o.id = d.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.payments py LEFT JOIN dbo.organizations o ON o.id = py.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.evidence e LEFT JOIN dbo.organizations o ON o.id = e.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.evidence_relationships er LEFT JOIN dbo.organizations o ON o.id = er.organization_id WHERE o.id IS NULL
    UNION ALL
    SELECT 1 FROM dbo.audit_logs al LEFT JOIN dbo.organizations o ON o.id = al.organization_id WHERE al.organization_id IS NOT NULL AND o.id IS NULL
)
BEGIN
    THROW 50002, ''Invalid organization_id references detected. Fix orphaned rows before proceeding.'', 1;
END;';
EXEC sp_executesql @gate_sql;

-- ----------------------------------------------------------------------------
-- Step 4: Drop dependent FKs/indexes on organization_id temporarily, enforce
--         NOT NULL on business tables, and recreate FKs + tenant indexes
-- ----------------------------------------------------------------------------
DECLARE @drop_org_deps NVARCHAR(MAX) = N'';
SELECT @drop_org_deps = @drop_org_deps +
    N'ALTER TABLE dbo.' + QUOTENAME(OBJECT_NAME(fk.parent_object_id)) + N' DROP CONSTRAINT ' + QUOTENAME(fk.name) + N';' + CHAR(10)
FROM sys.foreign_keys fk
JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
JOIN sys.columns c ON fkc.parent_object_id = c.object_id AND fkc.parent_column_id = c.column_id
WHERE OBJECT_NAME(fk.parent_object_id) IN (
    N'customers', N'purchase_orders', N'invoices', N'deliveries', N'payments', N'evidence', N'evidence_relationships'
) AND c.name = N'organization_id';
IF LEN(@drop_org_deps) > 0 EXEC sp_executesql @drop_org_deps;

DECLARE @drop_org_idx NVARCHAR(MAX) = N'';
SELECT @drop_org_idx = @drop_org_idx +
    N'DROP INDEX ' + QUOTENAME(i.name) + N' ON dbo.' + QUOTENAME(t.name) + N';' + CHAR(10)
FROM sys.indexes i
JOIN sys.tables t ON i.object_id = t.object_id
JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id
JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
WHERE t.name IN (
    N'customers', N'purchase_orders', N'invoices', N'deliveries', N'payments', N'evidence', N'evidence_relationships'
) AND c.name = N'organization_id' AND i.is_primary_key = 0 AND i.is_unique_constraint = 0;
IF LEN(@drop_org_idx) > 0 EXEC sp_executesql @drop_org_idx;

EXEC sp_executesql N'
ALTER TABLE dbo.customers ALTER COLUMN organization_id INT NOT NULL;
ALTER TABLE dbo.purchase_orders ALTER COLUMN organization_id INT NOT NULL;
ALTER TABLE dbo.invoices ALTER COLUMN organization_id INT NOT NULL;
ALTER TABLE dbo.deliveries ALTER COLUMN organization_id INT NOT NULL;
ALTER TABLE dbo.payments ALTER COLUMN organization_id INT NOT NULL;
ALTER TABLE dbo.evidence ALTER COLUMN organization_id INT NOT NULL;
ALTER TABLE dbo.evidence_relationships ALTER COLUMN organization_id INT NOT NULL;';

IF OBJECT_ID(N'dbo.FK_customers_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.customers ADD CONSTRAINT FK_customers_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_purchase_orders_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.purchase_orders ADD CONSTRAINT FK_purchase_orders_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_invoices_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.invoices ADD CONSTRAINT FK_invoices_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_deliveries_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.deliveries ADD CONSTRAINT FK_deliveries_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_payments_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.payments ADD CONSTRAINT FK_payments_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_evidence_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.evidence ADD CONSTRAINT FK_evidence_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_evidence_relationships_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.evidence_relationships ADD CONSTRAINT FK_evidence_relationships_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';
IF OBJECT_ID(N'dbo.FK_audit_logs_organization', N'F') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.audit_logs ADD CONSTRAINT FK_audit_logs_organization FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id);';

EXEC sp_executesql N'
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_customers_organization_id'' AND object_id = OBJECT_ID(N''dbo.customers''))
    CREATE INDEX ix_customers_organization_id ON dbo.customers(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_customers_org_name'' AND object_id = OBJECT_ID(N''dbo.customers''))
    CREATE INDEX ix_customers_org_name ON dbo.customers(organization_id, company_name);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_invoices_organization_id'' AND object_id = OBJECT_ID(N''dbo.invoices''))
    CREATE INDEX ix_invoices_organization_id ON dbo.invoices(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_invoices_org_customer'' AND object_id = OBJECT_ID(N''dbo.invoices''))
    CREATE INDEX ix_invoices_org_customer ON dbo.invoices(organization_id, customer_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_purchase_orders_organization_id'' AND object_id = OBJECT_ID(N''dbo.purchase_orders''))
    CREATE INDEX ix_purchase_orders_organization_id ON dbo.purchase_orders(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_purchase_orders_org_customer'' AND object_id = OBJECT_ID(N''dbo.purchase_orders''))
    CREATE INDEX ix_purchase_orders_org_customer ON dbo.purchase_orders(organization_id, customer_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_deliveries_organization_id'' AND object_id = OBJECT_ID(N''dbo.deliveries''))
    CREATE INDEX ix_deliveries_organization_id ON dbo.deliveries(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_deliveries_org_po'' AND object_id = OBJECT_ID(N''dbo.deliveries''))
    CREATE INDEX ix_deliveries_org_po ON dbo.deliveries(organization_id, purchase_order_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_payments_organization_id'' AND object_id = OBJECT_ID(N''dbo.payments''))
    CREATE INDEX ix_payments_organization_id ON dbo.payments(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_payments_org_invoice'' AND object_id = OBJECT_ID(N''dbo.payments''))
    CREATE INDEX ix_payments_org_invoice ON dbo.payments(organization_id, invoice_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_evidence_organization_id'' AND object_id = OBJECT_ID(N''dbo.evidence''))
    CREATE INDEX ix_evidence_organization_id ON dbo.evidence(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_evidence_org_category'' AND object_id = OBJECT_ID(N''dbo.evidence''))
    CREATE INDEX ix_evidence_org_category ON dbo.evidence(organization_id, document_category);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_evidence_relationships_organization_id'' AND object_id = OBJECT_ID(N''dbo.evidence_relationships''))
    CREATE INDEX ix_evidence_relationships_organization_id ON dbo.evidence_relationships(organization_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N''ix_audit_logs_org_entity'' AND object_id = OBJECT_ID(N''dbo.audit_logs''))
    CREATE INDEX ix_audit_logs_org_entity ON dbo.audit_logs(organization_id, entity_type, entity_id);';

-- ----------------------------------------------------------------------------
-- Step 5: Replace global single-column UQ__* constraints with org-scoped UQ
-- ----------------------------------------------------------------------------
DECLARE @drop_uq_sql NVARCHAR(MAX) = N'';
SELECT @drop_uq_sql = @drop_uq_sql +
    N'ALTER TABLE dbo.' + QUOTENAME(t.name) + N' DROP CONSTRAINT ' + QUOTENAME(kc.name) + N';' + CHAR(10)
FROM sys.key_constraints kc
JOIN sys.tables t ON kc.parent_object_id = t.object_id
JOIN sys.index_columns ic ON kc.parent_object_id = ic.object_id AND kc.unique_index_id = ic.index_id
JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
WHERE kc.type = 'UQ'
  AND (
    (t.name = N'invoices' AND c.name = N'invoice_number')
    OR (t.name = N'purchase_orders' AND c.name = N'po_number')
    OR (t.name = N'deliveries' AND c.name = N'delivery_number')
    OR (t.name = N'payments' AND c.name = N'payment_reference')
  )
  AND (SELECT COUNT(*) FROM sys.index_columns ic2 WHERE ic2.object_id = ic.object_id AND ic2.index_id = ic.index_id) = 1;
IF LEN(@drop_uq_sql) > 0 EXEC sp_executesql @drop_uq_sql;

IF OBJECT_ID(N'dbo.uq_invoices_org_number', N'UQ') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.invoices ADD CONSTRAINT uq_invoices_org_number UNIQUE (organization_id, invoice_number);';
IF OBJECT_ID(N'dbo.uq_purchase_orders_org_number', N'UQ') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.purchase_orders ADD CONSTRAINT uq_purchase_orders_org_number UNIQUE (organization_id, po_number);';
IF OBJECT_ID(N'dbo.uq_deliveries_org_number', N'UQ') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.deliveries ADD CONSTRAINT uq_deliveries_org_number UNIQUE (organization_id, delivery_number);';
IF OBJECT_ID(N'dbo.uq_payments_org_reference', N'UQ') IS NULL
    EXEC sp_executesql N'ALTER TABLE dbo.payments ADD CONSTRAINT uq_payments_org_reference UNIQUE (organization_id, payment_reference);';

COMMIT TRANSACTION;
