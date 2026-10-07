@echo off
setlocal
cd /d "%~dp0"

echo Setting up URL Request Sender...
echo.

where python >nul 2>&1
if errorlevel 1 (
    where py >nul 2>&1
    if errorlevel 1 (
        echo ERROR: Python 3.10 or newer was not found.
        echo Install Python and make sure it is available on PATH.
        goto :failed
    )
    set "PYTHON=py -3"
) else (
    set "PYTHON=python"
)

%PYTHON% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo ERROR: Python 3.10 or newer is required.
    %PYTHON% --version
    goto :failed
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    %PYTHON% -m venv .venv
    if errorlevel 1 goto :failed
) else (
    echo Reusing existing .venv...
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 goto :failed

echo.
echo Installing Python dependencies from local packages...

python -m pip install --upgrade pip --no-index --find-links="%~dp0packages"
if errorlevel 1 goto :failed

python -m pip install --no-index --find-links="%~dp0packages" -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo Setup completed successfully.
echo Opening a command prompt with .venv activated...

start "URL Request Sender - .venv" cmd /k "call .venv\Scripts\activate.bat"

exit /b 0

:failed
echo.
echo Setup failed. Review the error above and try again.
pause
exit /b 1