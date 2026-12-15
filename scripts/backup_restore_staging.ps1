param(
    [string]$SourceDb = "ProofChainAI_Test",
    [string]$TargetDb = "ProofChainAI_Staging",
    [string]$BackupDir = "backups"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$stamp = Get-Date -Format "yyyyMMddTHHmmssZ"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
New-Item -ItemType Directory -Force -Path "reports/final-production-readiness/evidence" | Out-Null
$log = "reports/final-production-readiness/evidence/staging_backup_restore_$stamp.log"

function Write-Log([string]$Message) {
    $line = "$(Get-Date -Format o) $Message"
    Write-Host $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

function Invoke-Checked([string]$Label, [scriptblock]$Action) {
    Write-Log "RUN: $Label"
    & $Action 2>&1 | ForEach-Object { Write-Log "  $_" }
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

$sqlcmd = "C:\Program Files\Microsoft SQL Server\Client SDK\ODBC\180\Tools\Binn\SQLCMD.EXE"
if (-not (Test-Path $sqlcmd)) {
    $sqlcmd = (Get-Command sqlcmd).Source
}

$envFile = Join-Path $repo ".env.staging"
if (-not (Test-Path $envFile)) {
    throw ".env.staging is missing; copy .env.staging.example and set local staging secrets."
}
$envVars = @{}
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^([^=]+)=(.*)$') { $envVars[$matches[1]] = $matches[2] }
}
$saPassword = $envVars["STAGING_SA_PASSWORD"]
if (-not $saPassword) { throw "STAGING_SA_PASSWORD is not set in .env.staging" }

$composeArgs = @("compose", "--env-file", ".env.staging", "--env-file", ".env.staging.phase2", "-f", "docker-compose.staging.yml")
$container = (& docker @composeArgs ps -q sqlserver).Trim()
if (-not $container) {
    throw "The staging SQL Server container is not running. Start it with: docker compose --env-file .env.staging --env-file .env.staging.phase2 -f docker-compose.staging.yml up -d sqlserver"
}
Write-Log "Source database: $SourceDb"
Write-Log "Target database: $TargetDb"
Write-Log "SQL Server container: $container"

$backupPath = Join-Path (Resolve-Path $BackupDir).Path "$SourceDb-$stamp.bak"
Invoke-Checked "BACKUP DATABASE $SourceDb" {
    & $sqlcmd -S localhost -E -C -b -Q "BACKUP DATABASE [$SourceDb] TO DISK=N'$backupPath' WITH COPY_ONLY, COMPRESSION, CHECKSUM, INIT, STATS=10;"
}

$hash = (Get-FileHash -Algorithm SHA256 -Path $backupPath).Hash
$size = (Get-Item $backupPath).Length
Write-Log "Backup file: $backupPath"
Write-Log "Backup bytes: $size"
Write-Log "Backup SHA256: $hash"

Invoke-Checked "RESTORE VERIFYONLY" {
    & $sqlcmd -S localhost -E -C -b -Q "RESTORE VERIFYONLY FROM DISK=N'$backupPath' WITH CHECKSUM;"
}

$fileRows = & $sqlcmd -S localhost -E -C -h -1 -W -Q "SET NOCOUNT ON; SELECT name FROM [$SourceDb].sys.database_files ORDER BY file_id;" | Where-Object { $_.Trim() }
$dataLogical = $fileRows[0].Trim()
$logLogical = $fileRows[1].Trim()
Write-Log "Logical files: data=$dataLogical log=$logLogical"

$containerDir = "/var/opt/mssql/backup"
Invoke-Checked "Prepare container backup directory" { & docker exec $container mkdir -p $containerDir }
Invoke-Checked "Copy backup into container" { & docker cp $backupPath "${container}:$containerDir/restore.bak" }

$remoteSqlcmd = "/opt/mssql-tools18/bin/sqlcmd"
& docker exec $container test -x $remoteSqlcmd
if ($LASTEXITCODE -ne 0) { $remoteSqlcmd = "/opt/mssql-tools/bin/sqlcmd" }
Write-Log "Container sqlcmd: $remoteSqlcmd"

$restoreSql = @"
SET NOCOUNT ON;
IF DB_ID(N'$TargetDb') IS NOT NULL
BEGIN
    ALTER DATABASE [$TargetDb] SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE [$TargetDb];
END;
RESTORE DATABASE [$TargetDb] FROM DISK=N'$containerDir/restore.bak'
WITH MOVE N'$dataLogical' TO N'/var/opt/mssql/data/$TargetDb.mdf',
     MOVE N'$logLogical' TO N'/var/opt/mssql/data/${TargetDb}_log.ldf',
     REPLACE, RECOVERY, STATS=10;
"@
Write-Log "RUN: RESTORE DATABASE $TargetDb"
$restoreSql | & docker exec -i $container $remoteSqlcmd -S localhost -U sa -P $saPassword -C -b 2>&1 |
    ForEach-Object { Write-Log "  $_" }
if ($LASTEXITCODE -ne 0) {
    throw "RESTORE DATABASE $TargetDb failed with exit code $LASTEXITCODE"
}

$verifySql = @"
SET NOCOUNT ON;
SELECT 'database=' + DB_NAME();
SELECT 'tables=' + CAST(COUNT(*) AS VARCHAR(20)) FROM sys.tables;
SELECT 'users=' + CAST(COUNT(*) AS VARCHAR(20)) FROM dbo.users;
SELECT 'organizations=' + CAST(COUNT(*) AS VARCHAR(20)) FROM dbo.organizations;
SELECT 'customers=' + CAST(COUNT(*) AS VARCHAR(20)) FROM dbo.customers;
SELECT 'invoices=' + CAST(COUNT(*) AS VARCHAR(20)) FROM dbo.invoices;
SELECT 'payments=' + CAST(COUNT(*) AS VARCHAR(20)) FROM dbo.payments;
SELECT 'evidence=' + CAST(COUNT(*) AS VARCHAR(20)) FROM dbo.evidence;
"@
Write-Log "RUN: verify restored database"
$verifySql | & docker exec -i $container $remoteSqlcmd -S localhost -U sa -P $saPassword -C -b -h -1 -W -d $TargetDb 2>&1 |
    ForEach-Object { Write-Log "  $_" }
if ($LASTEXITCODE -ne 0) {
    throw "Restore verification failed with exit code $LASTEXITCODE"
}

Write-Log "BACKUP_RESTORE_RESULT=SUCCESS"
Write-Host "Log: $log"
