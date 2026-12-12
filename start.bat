@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not "%~1"=="" (
    echo Run start.bat without arguments.
    exit /b 2
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -V >nul 2>nul && goto venv
)
py -3.12 -V >nul 2>nul && goto python312
py -3.13 -V >nul 2>nul && goto python313
py -3.14 -V >nul 2>nul && goto python314
python -m scripts.dev
exit /b %errorlevel%

:venv
".venv\Scripts\python.exe" -m scripts.dev
exit /b %errorlevel%

:python312
py -3.12 -m scripts.dev
exit /b %errorlevel%

:python313
py -3.13 -m scripts.dev
exit /b %errorlevel%

:python314
py -3.14 -m scripts.dev
exit /b %errorlevel%
