<#
.SYNOPSIS
Create a checksummed snapshot of the staging uploads and vector index.

The source is the running staging backend container's /data volume. Files are
copied to a timestamped folder and also archived as zip; nothing in the source
volume is modified or deleted. The database is backed up separately by
scripts/backup_staging_database.ps1.
#>
param(
    [string]$ComposeFile = "docker-compose.staging.yml",
    [string]$BackupRoot = "backups/staging"
)

$ErrorActionPreference = "Continue"
$PSNativeCommandUseErrorActionPreference = $false
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$target = Join-Path $BackupRoot "data-$stamp"
$evidence = "reports/final-production-readiness/evidence"
New-Item -ItemType Directory -Force -Path $target | Out-Null
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$log = Join-Path $evidence "staging_data_backup_$stamp.log"

function Write-Log([string]$Message) {
    $line = "$(Get-Date -Format o) $Message"
    Write-Host $line
    Add-Content -LiteralPath $log -Value $line -Encoding utf8
}

$composeArgs = @("compose", "--env-file", ".env.staging", "--env-file", ".env.staging.phase2", "-f", $ComposeFile)
$container = (& docker @composeArgs ps -q backend).Trim()
if (-not $container) { throw "The staging backend container is not running." }

foreach ($name in @("uploads", "vectors")) {
    $source = "/data/$name"
    $destination = Join-Path $target $name
    Write-Log "RUN: docker cp ${container}:$source -> $destination"
    & docker cp "${container}:$source" $destination 2>&1 | ForEach-Object { Write-Log "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "docker cp failed for $source" }
    if (-not (Test-Path $destination)) { throw "Copy did not produce $destination" }
    $archive = "$destination.zip"
    Write-Log "RUN: Compress-Archive $name"
    Compress-Archive -Path $destination -DestinationPath $archive -CompressionLevel Optimal -Force
}

$lines = Get-ChildItem -LiteralPath $target -Recurse -File |
    ForEach-Object {
        $relative = $_.FullName.Substring((Resolve-Path $target).Path.Length + 1)
        "$((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)  $relative"
    }
[System.IO.File]::WriteAllLines((Join-Path $target "SHA256SUMS.txt"), $lines, (New-Object System.Text.UTF8Encoding($false)))

$totalBytes = (Get-ChildItem -LiteralPath $target -Recurse -File | Measure-Object Length -Sum).Sum
Write-Log "snapshot_dir=$target"
Write-Log "file_count=$($lines.Count)"
Write-Log "total_bytes=$totalBytes"
Write-Log "DATA_BACKUP_RESULT=SUCCESS"
Write-Host "Snapshot: $target"
Write-Host "Log: $log"
