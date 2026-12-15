/*
  Manual DBA script for a disposable integration database.
  Review and execute explicitly; this script is never run by the test suite.
  It does not modify or reference the ProofChainAI application database.
*/
IF DB_ID(N'ProofChainAI_Test') IS NULL
BEGIN
    CREATE DATABASE [ProofChainAI_Test];
END;
GO

SELECT name, state_desc
FROM sys.databases
WHERE name = N'ProofChainAI_Test';
GO
