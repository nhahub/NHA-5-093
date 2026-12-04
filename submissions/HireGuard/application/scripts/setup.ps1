param(
    [string]$Python = "",
    [switch]$WithTests
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Confirm-Success([string]$Activity) {
    if ($LASTEXITCODE -ne 0) { throw "$Activity failed (exit code $LASTEXITCODE)." }
}

Push-Location -LiteralPath $root
try {
    $projectPython = Join-Path $root ".venv/Scripts/python.exe"
    if (!(Test-Path -LiteralPath $projectPython)) {
        if ($Python) {
            & $Python -c 'import sys; assert sys.version_info[:2] == (3, 12), "Python 3.12 is required"'
            Confirm-Success "Python version check"
            & $Python -m venv .venv
        } else {
            & py -3.12 -m venv .venv
        }
        Confirm-Success "Python virtual environment"
    }
    & $projectPython -c 'import sys; assert sys.version_info[:2] == (3, 12), "Python 3.12 is required"'
    Confirm-Success "Project Python version check"

    $requirements = if ($WithTests) { "requirements-test.txt" } else { "requirements.txt" }
    & $projectPython -m pip install -r $requirements
    Confirm-Success "Python dependencies"

    & pnpm --dir frontend install --frozen-lockfile --store-dir .pnpm-store
    Confirm-Success "Frontend dependencies"
    & pnpm --dir frontend build
    Confirm-Success "Frontend build"

    $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $root ".hg-tools/playwright"
    & $projectPython -m playwright install chromium --only-shell
    Confirm-Success "Chromium installation"
} finally {
    Pop-Location
}

