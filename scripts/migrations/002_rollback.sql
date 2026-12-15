-- ============================================================================
-- ProofChain AI — Rollback for Migration 002 (Phase 5 Evidence Intelligence)
-- WARNING: Destructive rollback of Phase 5 tables. Back up before executing.
-- ============================================================================

SET XACT_ABORT ON;
BEGIN TRANSACTION;

DROP TABLE IF EXISTS dbo.ai_evaluation_runs;
DROP TABLE IF EXISTS dbo.anomaly_findings;
DROP TABLE IF EXISTS dbo.ai_summaries;
DROP TABLE IF EXISTS dbo.document_chunks;
DROP TABLE IF EXISTS dbo.structured_extractions;
DROP TABLE IF EXISTS dbo.extracted_sections;
DROP TABLE IF EXISTS dbo.document_processing_runs;
DROP TABLE IF EXISTS dbo.document_metadata;

COMMIT TRANSACTION;

