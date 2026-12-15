# Scan the repository working tree for committed secrets without printing them.
# Loads the real local secrets from .env.staging / .env (when present), then
# scans every text file that is not a build artefact, upload, backup or env file.
# Only file paths, pattern names and match counts are printed.  Matched text and
# secret values are never captured or written to output.
#
# Run from the repository root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/scan_repo_secrets.ps1
# Prove the matcher can detect a leak (no repository scan, no values printed):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/scan_repo_secrets.ps1 -SelfTest
# Add known test credentials for a CI run without storing them in the repo:
#   $env:PROOFCHAIN_SCAN_EXTRA_SECRETS = "<credential>"   # comma-separated
# Exit code: 0 = no leaks found, 1 = unexpected match(es), 2 = setup problem.

param(
    [switch]$SelfTest,
    [int]$MaxFileBytes = 2097152
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Directories that never contain committable source or that are handled
# elsewhere (uploaded evidence, vector data, local backups, build caches).
$excludedDirNames = @(
    ".git", "venv", ".venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", "uploads", "data", "backups",
    "dist", "build", "certs"
)

$binaryExtensions = @(
    ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".gif", ".ico",
    ".xlsx", ".xls", ".docx", ".zip", ".gz", ".7z", ".bak", ".db",
    ".sqlite", ".vhdx", ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo",
    ".woff", ".woff2", ".ttf", ".otf", ".eot", ".mp4", ".mov", ".webp"
)

# Values that are intentionally present in the repository and are safe to keep.
# The LangSmith test sentinel asserts that tracing redaction never renders the
# key; it is a fixture, not a credential.
$allowedValues = @(
    "lsv2_secret_do_not_render"
)

# Generated audit artefacts that are not application source.  The pip-audit
# report contains a forged JWT used to demonstrate a fixed vulnerability.
$allowedPathPatterns = @(
    'p0_pip_audit\.txt$'
)

function Read-SecretFile([string]$path) {
    # Returns an ordered map of KEY -> value for a local env file.  Placeholder
    # values are skipped so the example templates can never poison the scan.
    $map = [ordered]@{}
    if (-not (Test-Path -LiteralPath $path)) { return $map }
    foreach ($line in Get-Content -LiteralPath $path -ErrorAction SilentlyContinue) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
            $name = $Matches[1]
            $value = $Matches[2].Trim().Trim('"').Trim("'")
            if ($value.Length -lt 8) { continue }
            if ($value -match '(?i)^(change|replace|your[-_]|example|placeholder|test-secret|dev-secret|changeme|dummy|proofchain-secret)') { continue }
            $map[$name] = $value
        }
    }
    return $map
}

$literalSecrets = [ordered]@{}
foreach ($file in @(".env.staging", ".env.staging.phase2", ".env.staging.phase3", ".env")) {
    $values = Read-SecretFile $file
    foreach ($name in $values.Keys) {
        if (-not $literalSecrets.Contains($name)) { $literalSecrets[$name] = $values[$name] }
    }
}

# Phase 3 generated key material lives under certs/ and is never committed.
# The directory is excluded from the content scan, so enforce that it is
# actually ignored before trusting that exclusion.
if (Test-Path -LiteralPath "certs") {
    $ignore = if (Test-Path -LiteralPath ".gitignore") { Get-Content -LiteralPath ".gitignore" -Raw } else { "" }
    if ($ignore -notmatch '(?m)^certs/$' -or $ignore -notmatch '(?m)^\*\.key$') {
        Write-Output "SETUP_ERROR certs/ exists but .gitignore does not exclude certs/ and *.key"
        exit 2
    }
}

# Optional extra credentials (for example staging test users) supplied by the
# caller so they can be checked without ever being written into the repository.
$extra = $env:PROOFCHAIN_SCAN_EXTRA_SECRETS
if ($extra) {
    $index = 0
    foreach ($item in $extra.Split(",")) {
        $value = $item.Trim()
        if ($value.Length -ge 8) {
            $index++
            $literalSecrets["EXTRA_$index"] = $value
        }
    }
}

# High-signal shapes that are unsafe regardless of which environment produced
# them.  The encoded-connection rule requires the ODBC context so that a bare
# mention of the token in documentation is not reported as a leak.
$genericPatterns = [ordered]@{
    "private_key_block"               = "-----BEGIN (ENCRYPTED |RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
    "aws_access_key"                  = "\bAKIA[0-9A-Z]{16}\b"
    "github_token"                    = "\bgh[pousr]_[A-Za-z0-9]{20,}\b"
    "groq_api_key"                    = "\bgsk_[A-Za-z0-9]{20,}\b"
    "langsmith_api_key"               = "\blsv2_[A-Za-z0-9_\-]{20,}\b"
    "jwt_literal"                     = "\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"
    "bearer_token"                    = "Bearer\s+eyJ[A-Za-z0-9_\-\.]{20,}"
    "connection_string_with_password" = '(?i)mssql\+pyodbc://[^\s"'']*PWD=[^;\s"'']{4,}'
    "encoded_connection_password"     = '(?i)odbc_connect=[^\s"'']*PWD%3D[A-Za-z0-9%]{4,}'
    "assigned_secret_value"           = '(?i)(JWT_SECRET|DB_PASSWORD|SA_PASSWORD|API_KEY|SECRET_KEY)\s*[:=]\s*["'']?[A-Za-z0-9+/=_\-]{24,}["'']?'
}

# Returns an ordered map of pattern name -> match count for one text blob.
# Only counts are returned; matched text is never captured or printed.
function Get-SecretCounts([string]$text) {
    foreach ($allowed in $allowedValues) { $text = $text.Replace($allowed, "") }
    $counts = [ordered]@{}
    foreach ($name in $literalSecrets.Keys) {
        $counts["SECRET_$name"] = ([regex]::Matches($text, [regex]::Escape($literalSecrets[$name]))).Count
    }
    foreach ($name in $genericPatterns.Keys) {
        $counts[$name] = ([regex]::Matches($text, $genericPatterns[$name])).Count
    }
    return $counts
}

function Get-ScannableFiles([string]$dir) {
    foreach ($item in Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue) {
        if ($item.PSIsContainer) {
            if ($excludedDirNames -contains $item.Name) { continue }
            Get-ScannableFiles $item.FullName
        }
        else {
            $item
        }
    }
}

if ($SelfTest) {
    # Build a synthetic blob that contains every detectable shape, then confirm
    # the matcher finds all of them.  Values stay in memory and are not printed.
    $fakeKeyHeader = "-----BEGIN " + "RSA PRIVATE KEY-----"
    $fakeAws = "AKIA" + "ABCDEFGHIJKLMNOP"
    $fakeGithub = "ghp_" + ("0123456789abcdefghij" * 2)
    $fakeGroq = "gsk_" + ("0123456789abcdefghij" * 2)
    $fakeLangsmith = "lsv2_" + ("0123456789abcdefghij" * 2)
    $fakeJwt = ("eyJ" + "hbGciOiJIUzI1NiJ9") + "." + ("eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0") + "." + "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"

    $fake = "probe " + $fakeKeyHeader
    $fake += " " + $fakeAws
    $fake += " " + $fakeGithub
    $fake += " " + $fakeGroq
    $fake += " " + $fakeLangsmith
    $fake += " token=" + $fakeJwt
    $fake += " header=Bearer " + $fakeJwt
    $fake += " url=mssql+pyodbc://sa:PWD=" + "redacted@db"
    $fake += " url2=mssql+pyodbc:///?odbc_connect=DRIVER%3Dx%3BPWD%3D" + "S3cr3tV4lue"
    $fake += " PROOFCHAIN_DB_PASSWORD=" + ("AbCdEf0123456789" * 2)
    foreach ($name in $literalSecrets.Keys) {
        $fake += " $name=" + $literalSecrets[$name]
    }

    $counts = Get-SecretCounts $fake
    $expected = @($genericPatterns.Keys)
    foreach ($name in $literalSecrets.Keys) { $expected += "SECRET_$name" }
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

$files = @(Get-ScannableFiles $root)
$findings = 0
$filesWithFindings = 0
$setupErrors = 0
$rows = @()

foreach ($file in $files) {
    if ($binaryExtensions -contains $file.Extension.ToLowerInvariant()) { continue }
    $relative = Resolve-Path -Relative $file.FullName
    $skip = $false
    foreach ($pattern in $allowedPathPatterns) {
        if ($relative -match $pattern) { $skip = $true; break }
    }
    if ($skip) { continue }
    # Env files are either the local secret source or public templates; they are
    # never committed and are excluded from the working-tree scan.
    if ($file.Name -match '^\.env') { continue }
    if ($file.Length -gt $MaxFileBytes) { continue }

    try {
        $text = Get-Content -LiteralPath $file.FullName -Raw -ErrorAction Stop
    }
    catch {
        $setupErrors++
        continue
    }
    if ($null -eq $text -or $text.IndexOf([char]0) -ge 0) { continue }

    $counts = Get-SecretCounts $text
    $fileFindings = 0
    foreach ($pattern in $counts.Keys) {
        if ($counts[$pattern] -gt 0) {
            $fileFindings += $counts[$pattern]
            if ($rows.Count -lt 500) {
                $rows += [pscustomobject]@{
                    File    = $relative
                    Pattern = $pattern
                    Matches = $counts[$pattern]
                }
            }
        }
    }
    if ($fileFindings -gt 0) {
        $filesWithFindings++
        $findings += $fileFindings
    }
}

if ($rows.Count -gt 0) {
    $rows | Format-Table -AutoSize | Out-String -Width 200 | Write-Output
}
"TOTAL_SECRET_FILES=$filesWithFindings"
"TOTAL_SECRET_PATTERN_MATCHES=$findings"
if ($setupErrors -gt 0) {
    "SETUP_ERRORS=$setupErrors"
    exit 2
}
if ($findings -gt 0) { exit 1 }
exit 0
