@echo off
setlocal EnableExtensions DisableDelayedExpansion

set "HIREGUARD_REQUIREMENTS=requirements.txt"
set "HIREGUARD_BOOTSTRAP="

:parse_options
if "%~1"=="" goto setup
if /I "%~1"=="--help" goto usage
if /I "%~1"=="--with-tests" (
    set "HIREGUARD_REQUIREMENTS=requirements-test.txt"
    shift /1
    goto parse_options
)
if /I "%~1"=="--python" (
    if "%~2"=="" goto invalid_option
    set "HIREGUARD_BOOTSTRAP=%~f2"
    shift /1
    shift /1
    goto parse_options
)
goto invalid_option

:setup
pushd "%~dp0.." || exit /b 1
set "HIREGUARD_PYTHON=%CD%\.venv\Scripts\python.exe"

set "HIREGUARD_STEP=Find Node.js on PATH"
where.exe node.exe >nul 2>&1 || goto failed
set "HIREGUARD_STEP=Find pnpm on PATH"
where.exe pnpm >nul 2>&1 || goto failed

if exist "%HIREGUARD_PYTHON%" goto python_ready
set "HIREGUARD_STEP=Create a virtual environment with Python 3.12"
if not defined HIREGUARD_BOOTSTRAP (
    py.exe -3.12 -m venv .venv || goto failed
    goto python_ready
)
"%HIREGUARD_BOOTSTRAP%" -c "import sys; assert sys.version_info[:2] == (3, 12), 'Python 3.12 is required'" || goto failed
"%HIREGUARD_BOOTSTRAP%" -m venv .venv || goto failed

:python_ready
set "HIREGUARD_STEP=Check the project Python version"
"%HIREGUARD_PYTHON%" -c "import sys; assert sys.version_info[:2] == (3, 12), 'Python 3.12 is required'" || goto failed

set "HIREGUARD_STEP=Install Python dependencies"
"%HIREGUARD_PYTHON%" -m pip install -r "%HIREGUARD_REQUIREMENTS%" || goto failed
set "HIREGUARD_STEP=Install frontend dependencies"
call pnpm --dir frontend install --frozen-lockfile --store-dir .pnpm-store || goto failed
set "HIREGUARD_STEP=Build the frontend"
call pnpm --dir frontend build || goto failed

set "PLAYWRIGHT_BROWSERS_PATH=%CD%\.hg-tools\playwright"
set "HIREGUARD_STEP=Install Chromium for PDF reports"
"%HIREGUARD_PYTHON%" -m playwright install chromium --only-shell || goto failed

popd
echo HireGuard setup finished. Run scripts\start.cmd to start the demo.
exit /b 0

:failed
echo HireGuard setup could not complete this step. %HIREGUARD_STEP%. 1>&2
popd
exit /b 1

:invalid_option
echo Use setup.cmd [--with-tests] [--python path-to-python.exe]. 1>&2
exit /b 2

:usage
echo setup.cmd [--with-tests] [--python path-to-python.exe]
exit /b 0
