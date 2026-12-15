#requires -Version 5.1
<#
.SYNOPSIS
    Create least-privilege staging SQL logins for the backend and MCP.

.DESCRIPTION
    Reads the existing SA password from .env.staging and the new login
    passwords from .env.staging.phase2, then applies idempotent logins,
    database users and grants inside the ProofChainAI_Staging database.

    Grantees:
      proofchain_backend  SELECT/INSERT/UPDATE/DELETE on schema dbo
      proofchain_mcp      SELECT on schema dbo, plus INSERT on audit_logs,
                          structured_extractions, ai_summaries,
                          ai_evaluation_runs, anomaly_findings, and UPDATE on
                          anomaly_findings for re-scans.

    `sa` is retained for recovery, the SQL healthcheck and the verifier's
    administrative fixture setup. The script never prints passwords and never
    changes the database or its data.

    Permission probes run afterwards inside EXECUTE AS USER and must match the
    expected allow/deny matrix, otherwise the script exits non-zero.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/apply_sql_least_privilege.ps1
#>
[CmdletBinding()]
param(
    [string]$Database = "ProofChainAI_Staging",
    [switch]$VerifyOnly
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$composeArgs = @("compose", "--env-file", ".env.staging", "--env-file", ".env.staging.phase2", "-f", "docker-compose.staging.yml")

function Read-EnvFile {
    param([string]$Path)
    if (-not (Test-Path $Path)) {
        throw "Missing $Path"
    }
    $values = @{}
    Get-Content $Path | ForEach-Object {
        if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
            $values[$matches[1]] = $matches[2].Trim()
        }
    }
    return $values
}

function ConvertTo-SqlLiteral {
    param([string]$Value)
    return "N'" + ($Value -replace "'", "''") + "'"
}

$baseEnv = Read-EnvFile (Join-Path $repo ".env.staging")
$phase2Env = Read-EnvFile (Join-Path $repo ".env.staging.phase2")

$saPassword = $baseEnv["STAGING_SA_PASSWORD"]
$backendPassword = $phase2Env["STAGING_BACKEND_DB_PASSWORD"]
$mcpPassword = $phase2Env["STAGING_MCP_DB_PASSWORD"]
if (-not $saPassword) { throw "STAGING_SA_PASSWORD missing from .env.staging" }
if (-not $backendPassword -or -not $mcpPassword) {
    throw "Run scripts/apply_phase2_secrets.ps1 first; phase 2 passwords are missing."
}

if ($Database -notmatch '^[A-Za-z0-9_]+$') {
    throw "Database name must be alphanumeric/underscore."
}

$backendLiteral = ConvertTo-SqlLiteral $backendPassword
$mcpLiteral = ConvertTo-SqlLiteral $mcpPassword

$loginSql = @"
SET NOCOUNT ON;
SET XACT_ABORT ON;
USE [master];

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'proofchain_backend')
    CREATE LOGIN [proofchain_backend] WITH PASSWORD = $backendLiteral, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;
ELSE
    ALTER LOGIN [proofchain_backend] WITH PASSWORD = $backendLiteral, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'proofchain_mcp')
    CREATE LOGIN [proofchain_mcp] WITH PASSWORD = $mcpLiteral, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;
ELSE
    ALTER LOGIN [proofchain_mcp] WITH PASSWORD = $mcpLiteral, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;

ALTER LOGIN [proofchain_backend] ENABLE;
ALTER LOGIN [proofchain_mcp] ENABLE;
"@

$grantSql = @"
SET NOCOUNT ON;
SET XACT_ABORT ON;
USE [$Database];

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'proofchain_backend' AND type = 'S')
    CREATE USER [proofchain_backend] FOR LOGIN [proofchain_backend];
ELSE
    ALTER USER [proofchain_backend] WITH LOGIN = [proofchain_backend];

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'proofchain_mcp' AND type = 'S')
    CREATE USER [proofchain_mcp] FOR LOGIN [proofchain_mcp];
ELSE
    ALTER USER [proofchain_mcp] WITH LOGIN = [proofchain_mcp];

-- Defensive: these logins must never hold ownership-level roles.
IF IS_ROLEMEMBER('db_owner', 'proofchain_backend') = 1 ALTER ROLE [db_owner] DROP MEMBER [proofchain_backend];
IF IS_ROLEMEMBER('db_owner', 'proofchain_mcp') = 1 ALTER ROLE [db_owner] DROP MEMBER [proofchain_mcp];
IF IS_ROLEMEMBER('db_ddladmin', 'proofchain_backend') = 1 ALTER ROLE [db_ddladmin] DROP MEMBER [proofchain_backend];
IF IS_ROLEMEMBER('db_ddladmin', 'proofchain_mcp') = 1 ALTER ROLE [db_ddladmin] DROP MEMBER [proofchain_mcp];
IF IS_ROLEMEMBER('db_securityadmin', 'proofchain_backend') = 1 ALTER ROLE [db_securityadmin] DROP MEMBER [proofchain_backend];
IF IS_ROLEMEMBER('db_securityadmin', 'proofchain_mcp') = 1 ALTER ROLE [db_securityadmin] DROP MEMBER [proofchain_mcp];

-- Backend: CRUD on the application schema, no DDL.
GRANT SELECT, INSERT, UPDATE, DELETE ON SCHEMA::dbo TO [proofchain_backend];

-- MCP: read everything, append-only audit/extraction/AI output.
GRANT SELECT ON SCHEMA::dbo TO [proofchain_mcp];
GRANT INSERT ON dbo.audit_logs TO [proofchain_mcp];
GRANT INSERT ON dbo.structured_extractions TO [proofchain_mcp];
GRANT INSERT ON dbo.ai_summaries TO [proofchain_mcp];
GRANT INSERT ON dbo.ai_evaluation_runs TO [proofchain_mcp];
GRANT INSERT ON dbo.anomaly_findings TO [proofchain_mcp];
GRANT UPDATE ON dbo.anomaly_findings TO [proofchain_mcp];
"@

$probeSql = @"
SET NOCOUNT ON;
USE [$Database];

EXECUTE AS USER = N'proofchain_backend';
SELECT 'backend:select_customers|' + CAST(HAS_PERMS_BY_NAME('dbo.customers','OBJECT','SELECT') AS varchar(1));
SELECT 'backend:insert_customers|' + CAST(HAS_PERMS_BY_NAME('dbo.customers','OBJECT','INSERT') AS varchar(1));
SELECT 'backend:update_customers|' + CAST(HAS_PERMS_BY_NAME('dbo.customers','OBJECT','UPDATE') AS varchar(1));
SELECT 'backend:delete_customers|' + CAST(HAS_PERMS_BY_NAME('dbo.customers','OBJECT','DELETE') AS varchar(1));
SELECT 'backend:alter_schema|' + CAST(HAS_PERMS_BY_NAME('dbo','SCHEMA','ALTER') AS varchar(1));
SELECT 'backend:control_database|' + CAST(HAS_PERMS_BY_NAME('$Database','DATABASE','CONTROL') AS varchar(1));
REVERT;

EXECUTE AS USER = N'proofchain_mcp';
SELECT 'mcp:select_customers|' + CAST(HAS_PERMS_BY_NAME('dbo.customers','OBJECT','SELECT') AS varchar(1));
SELECT 'mcp:insert_customers|' + CAST(HAS_PERMS_BY_NAME('dbo.customers','OBJECT','INSERT') AS varchar(1));
SELECT 'mcp:insert_audit_logs|' + CAST(HAS_PERMS_BY_NAME('dbo.audit_logs','OBJECT','INSERT') AS varchar(1));
SELECT 'mcp:update_audit_logs|' + CAST(HAS_PERMS_BY_NAME('dbo.audit_logs','OBJECT','UPDATE') AS varchar(1));
SELECT 'mcp:delete_audit_logs|' + CAST(HAS_PERMS_BY_NAME('dbo.audit_logs','OBJECT','DELETE') AS varchar(1));
SELECT 'mcp:insert_structured|' + CAST(HAS_PERMS_BY_NAME('dbo.structured_extractions','OBJECT','INSERT') AS varchar(1));
SELECT 'mcp:insert_summaries|' + CAST(HAS_PERMS_BY_NAME('dbo.ai_summaries','OBJECT','INSERT') AS varchar(1));
SELECT 'mcp:insert_eval|' + CAST(HAS_PERMS_BY_NAME('dbo.ai_evaluation_runs','OBJECT','INSERT') AS varchar(1));
SELECT 'mcp:insert_anomaly|' + CAST(HAS_PERMS_BY_NAME('dbo.anomaly_findings','OBJECT','INSERT') AS varchar(1));
SELECT 'mcp:update_anomaly|' + CAST(HAS_PERMS_BY_NAME('dbo.anomaly_findings','OBJECT','UPDATE') AS varchar(1));
SELECT 'mcp:delete_anomaly|' + CAST(HAS_PERMS_BY_NAME('dbo.anomaly_findings','OBJECT','DELETE') AS varchar(1));
SELECT 'mcp:alter_schema|' + CAST(HAS_PERMS_BY_NAME('dbo','SCHEMA','ALTER') AS varchar(1));
REVERT;
"@

function Invoke-Sql {
    param([string]$Sql)
    $previous = $env:SQLCMDPASSWORD
    $env:SQLCMDPASSWORD = $saPassword
    try {
        $output = $Sql | & docker @composeArgs exec -T -e SQLCMDPASSWORD sqlserver /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -h -1 -W -s "|" 2>&1
        return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = @($output) }
    }
    finally {
        if ($null -eq $previous) { Remove-Item Env:\SQLCMDPASSWORD -ErrorAction SilentlyContinue }
        else { $env:SQLCMDPASSWORD = $previous }
    }
}

if (-not $VerifyOnly) {
    Write-Host "Applying logins..."
    $r = Invoke-Sql $loginSql
    if ($r.ExitCode -ne 0) {
        $r.Output | Select-Object -Last 10 | ForEach-Object { Write-Host $_ }
        throw "Login creation failed (exit $($r.ExitCode))."
    }
    Write-Host "Applying grants on $Database..."
    $g = Invoke-Sql $grantSql
    if ($g.ExitCode -ne 0) {
        $g.Output | Select-Object -Last 10 | ForEach-Object { Write-Host $_ }
        throw "Grant application failed (exit $($g.ExitCode))."
    }
}

Write-Host "Verifying permission matrix..."
$p = Invoke-Sql $probeSql
if ($p.ExitCode -ne 0) {
    $p.Output | Select-Object -Last 15 | ForEach-Object { Write-Host $_ }
    throw "Permission probes failed (exit $($p.ExitCode))."
}

$expected = @{
    "backend:select_customers" = "1"
    "backend:insert_customers" = "1"
    "backend:update_customers" = "1"
    "backend:delete_customers" = "1"
    "backend:alter_schema" = "0"
    "backend:control_database" = "0"
    "mcp:select_customers" = "1"
    "mcp:insert_customers" = "0"
    "mcp:insert_audit_logs" = "1"
    "mcp:update_audit_logs" = "0"
    "mcp:delete_audit_logs" = "0"
    "mcp:insert_structured" = "1"
    "mcp:insert_summaries" = "1"
    "mcp:insert_eval" = "1"
    "mcp:insert_anomaly" = "1"
    "mcp:update_anomaly" = "1"
    "mcp:delete_anomaly" = "0"
    "mcp:alter_schema" = "0"
}

$actual = @{}
foreach ($line in $p.Output) {
    $text = [string]$line
    if ($text -match '^\s*([a-z0-9_:]+)\|([01])\s*$') {
        $actual[$matches[1]] = $matches[2]
    }
}

$failures = @()
foreach ($key in $expected.Keys) {
    $got = $actual[$key]
    if ($null -eq $got) {
        $failures += "$key missing"
    }
    elseif ($got -ne $expected[$key]) {
        $failures += "$key expected $($expected[$key]) got $got"
    }
}

Write-Host ("PROBES={0} PASSED={1} FAILED={2}" -f $expected.Count, ($expected.Count - $failures.Count), $failures.Count)
foreach ($key in ($expected.Keys | Sort-Object)) {
    $got = if ($null -eq $actual[$key]) { "missing" } else { $actual[$key] }
    Write-Host ("  {0} = {1} (expected {2})" -f $key, $got, $expected[$key])
}

if ($failures.Count -gt 0) {
    throw ("Permission matrix mismatch: " + ($failures -join "; "))
}

Write-Host "OK: least-privilege logins and grants verified."
exit 0
