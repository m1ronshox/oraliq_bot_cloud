$ErrorActionPreference = "Stop"

$testUrl = $env:TEST_DATABASE_URL
if ([string]::IsNullOrWhiteSpace($testUrl)) {
    Write-Error "TEST_DATABASE_URL must be set in the current process."
    exit 1
}
if (-not [string]::IsNullOrWhiteSpace($env:DATABASE_URL) -and $testUrl -eq $env:DATABASE_URL) {
    Write-Error "TEST_DATABASE_URL must not equal DATABASE_URL; refusing to run tests."
    exit 1
}

try {
    $env:DATABASE_URL = $testUrl
    & alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed." }

    $pgOutput = & python -m pytest -q -m pg 2>&1
    $pgExitCode = $LASTEXITCODE
    $pgOutput | Write-Output
    if ($pgExitCode -ne 0) { throw "PostgreSQL-marked tests failed." }
    $pgSummary = ($pgOutput -join " ")
    if ($pgSummary -notmatch "[0-9]+ passed" -or $pgSummary -match "[0-9]+ skipped") {
        throw "At least one PostgreSQL-marked test was skipped or no PostgreSQL test ran."
    }

    $allOutput = & python -m pytest -q 2>&1
    $allExitCode = $LASTEXITCODE
    $allOutput | Write-Output
    if ($allExitCode -ne 0) { throw "The full test suite failed." }
    $allSummary = ($allOutput -join " ")
    $passed = if ($allSummary -match "([0-9]+) passed") { $Matches[1] } else { "0" }
    $skipped = if ($allSummary -match "([0-9]+) skipped") { $Matches[1] } else { "0" }
    Write-Output "Tests passed: $passed; skipped: $skipped"
}
catch {
    Write-Error $_.Exception.Message
    exit 1
}
