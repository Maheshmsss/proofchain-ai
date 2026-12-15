<#
.SYNOPSIS
Create a checksum-verified, COPY_ONLY backup of a ProofChain AI database.

The database stays online, no database or volume is dropped, and the SQL
password is read from .env.staging and passed through SQLCMDPASSWORD rather
than being printed. TDE-encrypted databases produce TDE-encrypted backups.

.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/backup_staging_database.ps1
#>
param(
    [string]$Database = "ProofChainAI_Staging",
    [string]$BackupDir = "backups/staging",
    [string]$ComposeFile = "docker-compose.staging.yml"
)

$ErrorActionPreference = "Continue"
$PSNativeCommandUseErrorActionPreference = $false
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
New-Item -ItemType Directory -Force -Path "reports/final-production-readiness/evidence" | Out-Null
$log = "reports/final-production-readiness/evidence/staging_database_backup_$stamp.log"

function Write-Log([string]$Message) {
    $line = "$(Get-Date -Format o) $Message"
    Write-Host $line
    Add-Content -LiteralPath $log -Value $line -Encoding utf8
}

function Invoke-Checked([string]$Label, [scriptblock]$Action) {
    Write-Log "RUN: $Label"
    & $Action 2>&1 | ForEach-Object { Write-Log "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "$Label failed with exit code $LASTEXITCODE" }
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

$remoteDir = "/var/opt/mssql/backup"
$remoteFile = "$remoteDir/$Database-$stamp.bak"
$hostFile = Join-Path (Resolve-Path $BackupDir).Path "$Database-$stamp.bak"
$sqlcmd = "/opt/mssql-tools18/bin/sqlcmd"

Invoke-Checked "prepare container backup directory" { & docker exec $container mkdir -p $remoteDir }

$backupSql = "BACKUP DATABASE [$Database] TO DISK=N'$remoteFile' WITH COPY_ONLY, COMPRESSION, CHECKSUM, INIT, STATS=10;"
Write-Log "RUN: BACKUP DATABASE $Database (COPY_ONLY)"
$backupSql | & docker exec -i -e "SQLCMDPASSWORD=$saPassword" $container $sqlcmd -S localhost -U sa -C -b 2>&1 |
    ForEach-Object { Write-Log "  $_" }
if ($LASTEXITCODE -ne 0) { throw "BACKUP DATABASE failed with exit code $LASTEXITCODE" }

$verifySql = "RESTORE VERIFYONLY FROM DISK=N'$remoteFile' WITH CHECKSUM;"
Write-Log "RUN: RESTORE VERIFYONLY"
$verifySql | & docker exec -i -e "SQLCMDPASSWORD=$saPassword" $container $sqlcmd -S localhost -U sa -C -b 2>&1 |
    ForEach-Object { Write-Log "  $_" }
if ($LASTEXITCODE -ne 0) { throw "RESTORE VERIFYONLY failed with exit code $LASTEXITCODE" }

Invoke-Checked "copy backup to host" { & docker cp "${container}:$remoteFile" $hostFile }

$hash = (Get-FileHash -LiteralPath $hostFile -Algorithm SHA256).Hash
$size = (Get-Item -LiteralPath $hostFile).Length
$manifest = "$hostFile.sha256"
Set-Content -LiteralPath $manifest -Value "$hash  $(Split-Path -Leaf $hostFile)" -Encoding ascii

Write-Log "database=$Database"
Write-Log "backup_file=$hostFile"
Write-Log "backup_bytes=$size"
Write-Log "backup_sha256=$hash"
Write-Log "verify=SUCCESS"
Write-Log "BACKUP_RESULT=SUCCESS"
Write-Host "Backup: $hostFile"
Write-Host "Log: $log"
