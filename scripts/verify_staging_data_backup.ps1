<#
.SYNOPSIS
Verify the latest staging uploads/vector snapshot by extracting it to a
temporary directory and comparing every restored file with SHA256SUMS.txt.

Read-only with respect to backups; the extracted copy is kept under the
OpenCode temp directory and is not deleted by this script.
#>
param(
    [string]$BackupRoot = "backups/staging"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$snapshot = Get-ChildItem -LiteralPath $BackupRoot -Directory -Filter "data-*" |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $snapshot) { throw "No data-* snapshot found in $BackupRoot" }

$manifestPath = Join-Path $snapshot.FullName "SHA256SUMS.txt"
if (-not (Test-Path $manifestPath)) { throw "Snapshot has no SHA256SUMS.txt: $($snapshot.FullName)" }

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$extractRoot = Join-Path $env:TEMP "opencode\proofchain-data-verify-$stamp"
New-Item -ItemType Directory -Force -Path $extractRoot | Out-Null

foreach ($name in @("uploads", "vectors")) {
    $archive = Join-Path $snapshot.FullName "$name.zip"
    if (-not (Test-Path $archive)) { throw "Missing archive $archive" }
    Expand-Archive -LiteralPath $archive -DestinationPath $extractRoot -Force
}

$checked = 0
$failed = @()
Get-Content -LiteralPath $manifestPath | ForEach-Object {
    if ($_ -notmatch '^([0-9A-Fa-f]{64})\s+(.+)$') { return }
    $expected = $matches[1].ToUpperInvariant()
    $relative = $matches[2]
    if ($relative -match '^(uploads|vectors)[\\/]') {
        $candidate = Join-Path $extractRoot ($relative -replace '/', '\')
        if (-not (Test-Path $candidate)) {
            $failed += "missing:$relative"
        } else {
            $actual = (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash
            if ($actual -ne $expected) { $failed += "hash:$relative" }
        }
        $checked += 1
    }
}

Write-Host "snapshot=$($snapshot.Name)"
Write-Host "files_checked=$checked"
if ($failed.Count -gt 0) {
    Write-Host "failed=$($failed -join ',')"
    Write-Host "DATA_VERIFY_RESULT=FAIL"
    exit 1
}
Write-Host "extracted_copy=$extractRoot"
Write-Host "DATA_VERIFY_RESULT=PASS"
