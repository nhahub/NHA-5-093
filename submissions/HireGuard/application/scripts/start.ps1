$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$projectPython = Join-Path $root ".venv/Scripts/python.exe"
if (!(Test-Path -LiteralPath $projectPython)) {
    throw "Run .\scripts\setup.cmd before starting HireGuard."
}

Push-Location -LiteralPath (Join-Path $root "backend")
try {
    & $projectPython -X utf8 -m hireguard.run
    if ($LASTEXITCODE -ne 0) { throw "HireGuard exited with code $LASTEXITCODE." }
} finally {
    Pop-Location
}
