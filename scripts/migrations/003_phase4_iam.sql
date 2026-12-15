-- Phase 4 Wave 1: additive IAM column.
-- Safe to re-run. No data is deleted or rewritten.
-- Rollback: the nullable column is intentionally kept; dropping it requires
-- explicit approval and a fresh backup.

SET NOCOUNT ON;

IF COL_LENGTH('dbo.users', 'password_changed_at') IS NULL
BEGIN
    ALTER TABLE dbo.users ADD password_changed_at DATETIME2(6) NULL;
END;
