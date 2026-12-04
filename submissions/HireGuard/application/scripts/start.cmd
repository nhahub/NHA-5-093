@echo off
setlocal

set "HIREGUARD_ROOT=%~dp0.."
set "HIREGUARD_PYTHON=%HIREGUARD_ROOT%\.venv\Scripts\python.exe"
if not exist "%HIREGUARD_PYTHON%" (
    echo The HireGuard Python environment is missing. See README.md for setup.
    exit /b 1
)

pushd "%HIREGUARD_ROOT%\backend" || exit /b 1
"%HIREGUARD_PYTHON%" -X utf8 -m hireguard.run
set "HIREGUARD_EXIT=%ERRORLEVEL%"
popd
exit /b %HIREGUARD_EXIT%
