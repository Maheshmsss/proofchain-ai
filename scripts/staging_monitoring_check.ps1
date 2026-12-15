<#
.SYNOPSIS
Operational monitoring check for the isolated staging stack.

Checks container health, HTTPS endpoints through the edge, Redis auth ping,
database readiness, backup freshness/checksum, and host disk headroom. Emits a
JSON evidence file and exits 1 when any check fails.

This script is read-only. It does not restart, prune, delete or modify anything.
#>
param(
    [string]$ComposeFile = "docker-compose.staging.yml",
    [int]$MaxBackupAgeHours = 26,
    [int]$MinFreeDiskGb = 5
)

$ErrorActionPreference = "Continue"
$PSNativeCommandUseErrorActionPreference = $false
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$evidence = "reports/final-production-readiness/evidence"
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$jsonPath = Join-Path $evidence "staging_monitoring_$stamp.json"
$checks = New-Object System.Collections.Generic.List[object]

function Add-Check([string]$Name, [bool]$Passed, [string]$Detail = "") {
    $checks.Add([pscustomobject]@{ name = $Name; passed = $Passed; detail = $Detail })
    $status = if ($Passed) { "PASS" } else { "FAIL" }
    Write-Host "$status $Name :: $Detail"
}

$envFile = Join-Path $repo ".env.staging"
$envVars = @{}
foreach ($file in @($envFile, (Join-Path $repo ".env.staging.phase2"))) {
    if (-not (Test-Path $file)) { continue }
    Get-Content $file | ForEach-Object {
        if ($_ -match '^([^=]+)=(.*)$') { $envVars[$matches[1]] = $matches[2] }
    }
}
$redisPassword = $envVars["STAGING_REDIS_PASSWORD"]
$composeArgs = @("compose", "--env-file", ".env.staging", "--env-file", ".env.staging.phase2", "-f", $ComposeFile)

function Get-HttpCode([string]$Url) {
    $code = & curl.exe -s -o NUL -w "%{http_code}" --max-time 15 --ssl-no-revoke --cacert "certs/ca.crt" $Url 2>$null
    return "$code".Trim()
}

$expectedContainers = @(
    "proofchain-staging-sqlserver-1",
    "proofchain-staging-redis-1",
    "proofchain-staging-backend-1",
    "proofchain-staging-frontend-1",
    "proofchain-staging-mcp-1",
    "proofchain-staging-edge-1"
)
foreach ($name in $expectedContainers) {
    $health = (& docker inspect --format "{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}" $name 2>$null).Trim()
    Add-Check "container.$name" ($health -eq "healthy") $health
}

$apiHealth = Get-HttpCode "https://127.0.0.1:8000/health"
$apiReady = Get-HttpCode "https://127.0.0.1:8000/ready"
$mcpHealth = Get-HttpCode "https://127.0.0.1:8001/health"
$frontend = Get-HttpCode "https://127.0.0.1:5500/"
Add-Check "endpoint.api_health" ($apiHealth -eq "200") $apiHealth
Add-Check "endpoint.api_ready" ($apiReady -eq "200") $apiReady
Add-Check "endpoint.mcp_health" ($mcpHealth -eq "200") $mcpHealth
Add-Check "endpoint.frontend" ($frontend -eq "200") $frontend

if ($redisPassword) {
    $redis = (& docker @composeArgs exec -T -e "REDISCLI_AUTH=$redisPassword" redis redis-cli ping 2>$null).Trim()
    Add-Check "redis.authenticated_ping" ($redis -eq "PONG") $redis
} else {
    Add-Check "redis.authenticated_ping" $false "STAGING_REDIS_PASSWORD missing"
}

$latestBackup = Get-ChildItem -LiteralPath "backups/staging" -Filter "*.bak" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($latestBackup) {
    $ageHours = [math]::Round(((Get-Date) - $latestBackup.LastWriteTime).TotalHours, 2)
    Add-Check "backup.database_present" $true $latestBackup.Name
    Add-Check "backup.database_fresh" ($ageHours -le $MaxBackupAgeHours) "age_hours=$ageHours max=$MaxBackupAgeHours"
    $manifest = "$($latestBackup.FullName).sha256"
    if (Test-Path $manifest) {
        $expected = ((Get-Content -LiteralPath $manifest -Raw).Trim() -split "\s+")[0]
        $actual = (Get-FileHash -LiteralPath $latestBackup.FullName -Algorithm SHA256).Hash
        Add-Check "backup.sha256_matches" ($expected -eq $actual) "manifest_present"
    } else {
        Add-Check "backup.sha256_matches" $false "manifest missing"
    }
} else {
    Add-Check "backup.database_present" $false "no .bak in backups/staging"
    Add-Check "backup.database_fresh" $false "no backup"
    Add-Check "backup.sha256_matches" $false "no backup"
}

$latestSnapshot = Get-ChildItem -LiteralPath "backups/staging" -Directory -Filter "data-*" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($latestSnapshot) {
    $snapshotAge = [math]::Round(((Get-Date) - $latestSnapshot.LastWriteTime).TotalHours, 2)
    $hasUploads = Test-Path (Join-Path $latestSnapshot.FullName "uploads")
    $hasVectors = Test-Path (Join-Path $latestSnapshot.FullName "vectors")
    Add-Check "backup.data_snapshot" ($hasUploads -and $hasVectors) $latestSnapshot.Name
    Add-Check "backup.data_fresh" ($snapshotAge -le $MaxBackupAgeHours) "age_hours=$snapshotAge max=$MaxBackupAgeHours"
} else {
    Add-Check "backup.data_snapshot" $false "no data-* snapshot"
    Add-Check "backup.data_fresh" $false "no data snapshot"
}

$drive = (Get-Item $repo).PSDrive
$freeGb = [math]::Round($drive.Free / 1GB, 2)
Add-Check "host.free_disk" ($freeGb -ge $MinFreeDiskGb) "free_gb=$freeGb minimum=$MinFreeDiskGb"

$failed = @($checks | Where-Object { -not $_.passed } | ForEach-Object { $_.name })
$result = [pscustomobject]@{
    timestamp = $stamp
    total = $checks.Count
    passed = @($checks | Where-Object { $_.passed }).Count
    failed = $failed
    checks = $checks
}
$result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $jsonPath -Encoding utf8

Write-Host "Evidence: $jsonPath"
if ($failed.Count -gt 0) {
    Write-Host "MONITORING_RESULT=FAIL"
    exit 1
}
Write-Host "MONITORING_RESULT=PASS"
exit 0
