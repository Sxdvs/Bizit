@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "CHECK=import sys; print('Python', sys.version.split()[0]); sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12),(3,13),(3,14)) else 1)"
set "ENV=chatbot\.venv"
set "PY=%ENV%\Scripts\python.exe"
if exist "%PY%" (
    "%PY%" -I -c "%CHECK%" && goto run
    echo Existing environment is incompatible. Keeping it unchanged.
)
if exist "%ENV%\" set "ENV=chatbot\.venv-win"
set "PY=%ENV%\Scripts\python.exe"
if exist "%PY%" (
    "%PY%" -I -c "%CHECK%" && goto run
    echo Cannot use %ENV%. Rename it and run start.bat again.
    goto error
)

echo Looking for a compatible Python...
for %%V in (3.13 3.12 3.14 3.11) do (
    py -%%V -I -c "%CHECK%" 2>nul && (
        py -%%V -I -m venv "%ENV%" || goto venv_error
        goto run
    )
)
python -I -c "%CHECK%" 2>nul && (
    python -I -m venv "%ENV%" || goto venv_error
    goto run
)
echo Python 3.11 to 3.14 is required. Install Python 3.13 alongside your current version.
echo In PowerShell, run: winget install -e --id Python.Python.3.13
echo Then reopen start.bat.
goto error

:run
"%PY%" -m pip install --disable-pip-version-check -r chatbot\requirements.txt || goto pip_error
"%PY%" chatbot\run.py %*
if errorlevel 1 goto error
exit /b 0

:venv_error
echo Could not create %ENV%. Check the Python installation and folder permissions.
goto error
:pip_error
echo Dependency installation failed. See the pip output above.
:error
pause
exit /b 1
