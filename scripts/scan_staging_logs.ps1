# Scan the staging container logs for leaked secrets without printing them.
# Reads the secrets from .env.staging, greps the combined `docker compose logs`
# of every container in the staging project, and reports only counts and
# service names.  Missing or stopped containers are reported and skipped.
#
# Run from the repository root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/scan_staging_logs.ps1
# Prove the matcher can detect a leak (no Docker needed):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/scan_staging_logs.ps1 -SelfTest
# Exit code: 0 = no leaks found, 1 = unexpected match(es), 2 = setup problem.

param([switch]$SelfTest)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$envFile = ".env.staging"
$phase2EnvFile = ".env.staging.phase2"
$phase3EnvFile = ".env.staging.phase3"
if (-not (Test-Path $envFile)) {
    Write-Output "SETUP_ERROR missing $envFile"
    exit 2
}
if (-not (Test-Path $phase2EnvFile)) {
    Write-Output "SETUP_ERROR missing $phase2EnvFile (run scripts/apply_phase2_secrets.ps1)"
    exit 2
}
if (-not (Test-Path $phase3EnvFile)) {
    Write-Output "SETUP_ERROR missing $phase3EnvFile (run scripts/apply_phase3_secrets.ps1)"
    exit 2
}

function Read-EnvSecret([string]$path, [string]$name) {
    foreach ($line in Get-Content $path) {
        if ($line.StartsWith("$name=")) {
            $value = $line.Substring($name.Length + 1).Trim()
            if ([string]::IsNullOrWhiteSpace($value)) { break }
            return $value
        }
    }
    Write-Output "SETUP_ERROR $name is empty or missing in $path"
    exit 2
}

$secrets = [ordered]@{
    "SA_PASSWORD"              = Read-EnvSecret $envFile "STAGING_SA_PASSWORD"
    "JWT_SECRET"               = Read-EnvSecret $envFile "STAGING_JWT_SECRET"
    "BACKEND_DB_PASSWORD"      = Read-EnvSecret $phase2EnvFile "STAGING_BACKEND_DB_PASSWORD"
    "MCP_DB_PASSWORD"          = Read-EnvSecret $phase2EnvFile "STAGING_MCP_DB_PASSWORD"
    "REDIS_PASSWORD"           = Read-EnvSecret $phase2EnvFile "STAGING_REDIS_PASSWORD"
    "CA_KEY_PASSPHRASE"        = Read-EnvSecret $phase3EnvFile "STAGING_CA_KEY_PASSPHRASE"
    "TDE_MASTER_KEY_PASSWORD"  = Read-EnvSecret $phase3EnvFile "STAGING_TDE_MASTER_KEY_PASSWORD"
    "TDE_CERT_BACKUP_PASSWORD" = Read-EnvSecret $phase3EnvFile "STAGING_TDE_CERT_BACKUP_PASSWORD"
}

# Patterns that should never appear in logs even though they are not secrets.
$patterns = [ordered]@{
    "connection_string_with_password" = "mssql\+pyodbc://[^\s]*PWD="
    # SQLAlchemy percent-encodes the ODBC string, so "PWD=" becomes "PWD%3D".
    "encoded_connection_password"     = "PWD%3D"
    "bearer_token"                    = "Bearer eyJ[A-Za-z0-9_\-]{20,}"
    "private_key_block"               = "-----BEGIN (ENCRYPTED |RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
}

# Returns an ordered map of pattern name -> match count for one log blob.
# Only counts are returned; matched text is never captured or printed.
function Get-LeakCounts([string]$logs) {
    $counts = [ordered]@{}
    foreach ($name in $secrets.Keys) {
        $counts[$name] = ([regex]::Matches($logs, [regex]::Escape($secrets[$name]))).Count
    }
    # A JWT secret could be embedded in a signed token; check the base64 form too.
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($secrets["JWT_SECRET"]))
    $counts["JWT_SECRET_BASE64"] = ([regex]::Matches($logs, [regex]::Escape($encoded))).Count
    foreach ($name in $patterns.Keys) {
        $counts[$name] = ([regex]::Matches($logs, $patterns[$name])).Count
    }
    return $counts
}

if ($SelfTest) {
    # Build a synthetic log line that contains every leak shape, then confirm
    # the matcher finds all of them.  Values stay in memory and are not printed.
    $fakeJwt = ("eyJ" + "hbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9") + "." + ("eyJ" + "zdWIiOiJzZWxmdGVzdCJ9")
    $fakeLog = "probe SA={0} JWT={1} BACKEND={2} MCP={3} REDIS={4} Bearer {5}" -f `
        $secrets["SA_PASSWORD"], $secrets["JWT_SECRET"], $secrets["BACKEND_DB_PASSWORD"], `
        $secrets["MCP_DB_PASSWORD"], $secrets["REDIS_PASSWORD"], $fakeJwt
    $fakeLog += " url=mssql+pyodbc:///?odbc_connect=DRIVER%3Dx%3BPWD%3Dy"
    $fakeLog += " url2=mssql+pyodbc:///?odbc_connect=DRIVER%3Dx;PWD=y"
    $fakeLog += " b64=" + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($secrets["JWT_SECRET"]))
    $fakeLog += " ca=" + $secrets["CA_KEY_PASSPHRASE"] + " mk=" + $secrets["TDE_MASTER_KEY_PASSWORD"] + " cb=" + $secrets["TDE_CERT_BACKUP_PASSWORD"]
    $fakeLog += " " + ("-----BEGIN " + "ENCRYPTED PRIVATE KEY-----")
    $counts = Get-LeakCounts $fakeLog
    $expected = @("SA_PASSWORD", "JWT_SECRET", "BACKEND_DB_PASSWORD", "MCP_DB_PASSWORD", "REDIS_PASSWORD", "CA_KEY_PASSPHRASE", "TDE_MASTER_KEY_PASSWORD", "TDE_CERT_BACKUP_PASSWORD", "JWT_SECRET_BASE64", "bearer_token", "encoded_connection_password", "connection_string_with_password", "private_key_block")
    $missed = @($expected | Where-Object { $counts[$_] -lt 1 })
    foreach ($name in $counts.Keys) {
        "SELFTEST {0} matches={1}" -f $name, $counts[$name]
    }
    if ($missed.Count -gt 0) {
        "SELFTEST_FAIL undetected={0}" -f ($missed -join ",")
        exit 1
    }
    "SELFTEST_PASS"
    exit 0
}

$composeArgs = @("compose", "--env-file", $envFile, "--env-file", $phase2EnvFile, "-f", "docker-compose.staging.yml")

# Every container that belongs to this compose project, whatever its state.
$rows = & docker @composeArgs ps -a --format "{{.ID}}|{{.Service}}|{{.State}}" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Output "SETUP_ERROR cannot query docker containers (is the engine running?)"
    exit 2
}
$rows = @($rows | Where-Object { $_ -and $_.Trim() -match '\|' })

$findings = 0
$setupErrors = 0
$report = @()
if ($rows.Count -eq 0) {
    $report += [pscustomobject]@{ Service = "(none)"; State = "missing"; Pattern = "-"; Matches = 0; LogBytes = 0 }
}

foreach ($row in $rows) {
    $parts = $row -split '\|', 3
    $id = $parts[0]
    $service = $parts[1]
    $state = $parts[2]
    if (-not $service) { $service = $id.Substring(0, 12) }

    if ($state -ne "running") {
        $report += [pscustomobject]@{ Service = $service; State = $state; Pattern = "-"; Matches = 0; LogBytes = 0 }
        continue
    }

    $logs = (& docker @composeArgs logs --no-color --no-log-prefix $service 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0 -or $null -eq $logs) {
        $setupErrors++
        $report += [pscustomobject]@{ Service = $service; State = "log-error"; Pattern = "-"; Matches = 0; LogBytes = 0 }
        continue
    }
    $bytes = [Text.Encoding]::UTF8.GetByteCount($logs)

    $counts = Get-LeakCounts $logs
    foreach ($name in $counts.Keys) {
        if ($counts[$name] -gt 0) { $findings++ }
        $report += [pscustomobject]@{ Service = $service; State = $state; Pattern = $name; Matches = $counts[$name]; LogBytes = $bytes }
    }
}

$report | Format-Table -AutoSize | Out-String -Width 200 | Write-Output
"TOTAL_SECRET_PATTERN_MATCHES=$findings"
if ($setupErrors -gt 0) {
    "SETUP_ERRORS=$setupErrors"
    exit 2
}
if ($findings -gt 0) { exit 1 }
exit 0
