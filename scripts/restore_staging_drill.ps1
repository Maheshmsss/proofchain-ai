<#
.SYNOPSIS
Restore the latest staging database backup to a NEW scratch database and verify it.

Safety rules enforced by this script:
  * The source database ProofChainAI_Staging is never dropped, detached or overwritten.
  * The target must not already exist; the script aborts instead of using REPLACE.
  * The scratch database is deliberately left in place. Dropping it is a separate,
    explicitly approved operation.
  * The SQL password is read from .env.staging and passed through SQLCMDPASSWORD,
    never printed.
#>
param(
    [string]$BackupFile = "",
    [string]$SourceDatabase = "ProofChainAI_Staging",
    [string]$ComposeFile = "docker-compose.staging.yml"
)

$ErrorActionPreference = "Continue"
$PSNativeCommandUseErrorActionPreference = $false
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$drillDatabase = "ProofChainAI_Staging_Drill_$stamp"
$evidence = "reports/final-production-readiness/evidence"
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$log = Join-Path $evidence "staging_restore_drill_$stamp.log"

function Write-Log([string]$Message) {
    $line = "$(Get-Date -Format o) $Message"
    Write-Host $line
    Add-Content -LiteralPath $log -Value $line -Encoding utf8
}

$envFile = Join-Path $repo ".env.staging"
if (-not (Test-Path $envFile)) { throw ".env.staging is missing" }
$envVars = @{}
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^([^=]+)=(.*)$') { $envVars[$matches[1]] = $matches[2] }
}
$saPassword = $envVars["STAGING_SA_PASSWORD"]
if (-not $saPassword) { throw "STAGING_SA_PASSWORD is not set in .env.staging" }

$composeArgs = @("compose", "--env-file", ".env.staging", "--env-file", ".env.staging.phase2", "-f", $ComposeFile)
$container = (& docker @composeArgs ps -q sqlserver).Trim()
if (-not $container) { throw "The staging SQL Server container is not running." }
$sqlcmd = "/opt/mssql-tools18/bin/sqlcmd"

function Invoke-Sql([string]$Sql, [string]$Database = "master") {
    $arguments = @("exec", "-i", "-e", "SQLCMDPASSWORD=$saPassword", $container, $sqlcmd, "-S", "localhost", "-U", "sa", "-C", "-b", "-d", $Database, "-h", "-1", "-W", "-s", "|")
    $output = $Sql | & docker @arguments 2>&1
    return @{ ExitCode = $LASTEXITCODE; Output = @($output) }
}

if (-not $BackupFile) {
    $hostBackup = Get-ChildItem -LiteralPath "backups/staging" -Filter "*.bak" |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $hostBackup) { throw "No .bak file found in backups/staging" }
    $BackupFile = "/var/opt/mssql/backup/$($hostBackup.Name)"
}
Write-Log "backup_file=$BackupFile"
Write-Log "source_database=$SourceDatabase"
Write-Log "scratch_database=$drillDatabase"

& docker exec $container test -f $BackupFile 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    # Copy the host backup into the container when it is not already there.
    $hostName = Split-Path -Leaf $BackupFile
    $hostCandidate = Join-Path (Resolve-Path "backups/staging").Path $hostName
    if (-not (Test-Path $hostCandidate)) { throw "Backup not visible inside the container and not found on the host: $BackupFile" }
    Write-Log "RUN: docker cp $hostCandidate -> container:/var/opt/mssql/backup/$hostName"
    & docker cp $hostCandidate "${container}:/var/opt/mssql/backup/$hostName" 2>&1 | ForEach-Object { Write-Log "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "Could not copy the backup into the SQL Server container." }
    $BackupFile = "/var/opt/mssql/backup/$hostName"
}

$exists = Invoke-Sql "SET NOCOUNT ON; SELECT COUNT(*) FROM sys.databases WHERE name = N'$drillDatabase';"
if ($exists.ExitCode -ne 0) { throw "Could not query sys.databases." }
if (($exists.Output -join "").Trim() -ne "0") {
    throw "Scratch database $drillDatabase already exists; refusing to overwrite it."
}

Write-Log "RUN: RESTORE VERIFYONLY"
$verify = Invoke-Sql "RESTORE VERIFYONLY FROM DISK = N'$BackupFile' WITH CHECKSUM;"
$verify.Output | ForEach-Object { Write-Log "  $_" }
if ($verify.ExitCode -ne 0) { throw "RESTORE VERIFYONLY failed." }

Write-Log "RUN: RESTORE FILELISTONLY"
$fileList = Invoke-Sql "SET NOCOUNT ON; RESTORE FILELISTONLY FROM DISK = N'$BackupFile';"
$fileList.Output | ForEach-Object { Write-Log "  $_" }
if ($fileList.ExitCode -ne 0) { throw "RESTORE FILELISTONLY failed." }

$moves = @()
$dataIndex = 0
$logIndex = 0
foreach ($line in $fileList.Output) {
    $parts = $line -split "\|"
    if ($parts.Count -lt 3) { continue }
    $logical = $parts[0].Trim()
    $type = $parts[2].Trim()
    if (-not $logical -or ($type -ne "D" -and $type -ne "L")) { continue }
    $safe = $logical -replace "[^A-Za-z0-9_]", "_"
    if ($type -eq "D") {
        $dataIndex += 1
        $physical = "/var/opt/mssql/data/${drillDatabase}_${safe}_$dataIndex.mdf"
    } else {
        $logIndex += 1
        $physical = "/var/opt/mssql/data/${drillDatabase}_${safe}_$logIndex.ldf"
    }
    $moves += "MOVE N'$logical' TO N'$physical'"
}
if ($moves.Count -eq 0) { throw "Could not derive MOVE clauses from RESTORE FILELISTONLY." }

$moveClause = $moves -join ", "
$restoreSql = "RESTORE DATABASE [$drillDatabase] FROM DISK = N'$BackupFile' WITH $moveClause, RECOVERY, CHECKSUM, STATS = 10;"
$timer = [System.Diagnostics.Stopwatch]::StartNew()
Write-Log "RUN: RESTORE DATABASE to scratch"
$restore = Invoke-Sql $restoreSql
$timer.Stop()
$restore.Output | ForEach-Object { Write-Log "  $_" }
if ($restore.ExitCode -ne 0) { throw "RESTORE DATABASE failed." }
Write-Log "restore_seconds=$([math]::Round($timer.Elapsed.TotalSeconds,2))"

Write-Log "RUN: DBCC CHECKDB"
$check = Invoke-Sql "DBCC CHECKDB([$drillDatabase]) WITH NO_INFOMSGS;" $drillDatabase
$check.Output | ForEach-Object { Write-Log "  $_" }
if ($check.ExitCode -ne 0) { throw "DBCC CHECKDB reported errors." }

$tables = @(
    "organizations", "users", "organization_memberships", "customers", "invoices",
    "purchase_orders", "deliveries", "payments", "document_metadata", "audit_logs"
)
$countSql = ($tables | ForEach-Object { "SELECT '$($_)=' + CAST(COUNT_BIG(*) AS VARCHAR(30)) FROM dbo.[$($_)];" }) -join "`n"
$sourceCounts = Invoke-Sql "SET NOCOUNT ON; $countSql" $SourceDatabase
$drillCounts = Invoke-Sql "SET NOCOUNT ON; $countSql" $drillDatabase
if ($sourceCounts.ExitCode -ne 0) { throw "Could not read source table counts." }
if ($drillCounts.ExitCode -ne 0) { throw "Could not read restored table counts." }
$sourceMap = @{}
$sourceCounts.Output | Where-Object { $_ -match "=" } | ForEach-Object { $k, $v = $_ -split "=", 2; $sourceMap[$k] = $v }
$drillMap = @{}
$drillCounts.Output | Where-Object { $_ -match "=" } | ForEach-Object { $k, $v = $_ -split "=", 2; $drillMap[$k] = $v }
$mismatches = @()
foreach ($table in $tables) {
    $sourceValue = $sourceMap[$table]
    $drillValue = $drillMap[$table]
    Write-Log "count.$table source=$sourceValue restored=$drillValue"
    if ($sourceValue -ne $drillValue) { $mismatches += $table }
}
if ($mismatches.Count -gt 0) { throw "Row-count mismatch after restore: $($mismatches -join ', ')" }

$iam = Invoke-Sql "SET NOCOUNT ON; SELECT COL_LENGTH('dbo.users','password_changed_at');" $drillDatabase
Write-Log "users.password_changed_at_bytes=$(($iam.Output -join '').Trim())"

Write-Log "restore_drill=SUCCESS"
Write-Log "scratch_database_left_in_place=$drillDatabase"
Write-Log "cleanup_note=Dropping the scratch database requires explicit approval."
Write-Log "RESTORE_DRILL_RESULT=SUCCESS"
Write-Host "Scratch database: $drillDatabase"
Write-Host "Log: $log"
