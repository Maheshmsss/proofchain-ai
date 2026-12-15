# Database schema (current state)

SQLAlchemy models are defined under `backend/app/models/` and imported by `backend/app/database/base.py` for table discovery. The configured provider is Microsoft SQL Server through `mssql+pyodbc`, with connection settings read from `PROOFCHAIN_DB_*` environment variables.

Current tables are `customers`, `invoices`, `purchase_orders`, `deliveries`, `payments`, `evidence`, `evidence_relationships`, and `audit_logs`. Authentication foundation tables are `organizations`, `users`, and `organization_memberships`; they are not yet connected to legacy business records. Foreign keys and key uniqueness/check constraints are documented in [PROJECT_AUDIT.md](./PROJECT_AUDIT.md). There is no migration framework; `scripts/create_tables.py` calls SQLAlchemy `create_all`, which is not a safe production migration strategy.

## Legacy ownership migration plan (not executed)

The read-only diagnostic `scripts/diagnose_sqlserver.py` was run on 2026-12-11. SQL Server service status was Running, but both configured ODBC Driver 18 and an explicit Driver 17 probe failed before `sys.tables` access with `Encryption not supported on the client` / `No credentials are available in the security package`. No schema or row counts are fabricated, and no migration was executed.

1. Obtain read-only SQL Server metadata and row counts for every tenant-owned table.
2. Identify an existing customer/account boundary from source data or operational records.
3. Produce a reviewed record-to-organization mapping with an explicit `unassigned` state for ambiguous rows.
4. Back up the database and create a reversible migration adding organization ownership, foreign keys, and indexes to all tenant-owned records.
5. Validate counts, foreign-key integrity, and cross-organization relationship rejection in a dedicated test database.
6. Obtain approval before applying the migration to any shared or production database.

The current SQL Server inspection failed before schema access because ODBC Driver 18 reported encryption/credential negotiation failure. No schema or data was changed.

The application-side tenant columns and constraints remain prepared in ORM models, but SQL Server column/table existence and legacy ownership counts are **not verified** until a read-only connection succeeds. No migration has been executed.
