@echo off
setlocal
cd /d "%~dp0"
set "PY=chatbot\.venv\Scripts\python.exe"
if not exist "%PY%" (
    py -3 -m venv chatbot\.venv || goto error
)
"%PY%" -c "import sys; assert (3,12) <= sys.version_info[:2] <= (3,14)" || goto error
"%PY%" -m pip install --disable-pip-version-check -r chatbot\requirements.txt || goto error
"%PY%" chatbot\run.py %*
if errorlevel 1 goto error
exit /b 0
:error
echo Check Python 3.12-3.14 and PHP 8.2+ with curl.
pause
exit /b 1
