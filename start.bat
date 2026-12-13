@echo off
setlocal
cd /d "%~dp0" || exit /b 1

set "BIZIT_START_MODULE=scripts.dev"
if "%~1"=="" set "BIZIT_START_MODULE=scripts.launcher"
if /i "%~1"=="--no-browser" set "BIZIT_START_MODULE=scripts.launcher"

set "BIZIT_START_PYTHON=python"
py -3.12 -V >nul 2>nul && set "BIZIT_START_PYTHON=py -3.12" && goto run
py -3.13 -V >nul 2>nul && set "BIZIT_START_PYTHON=py -3.13" && goto run
py -3.14 -V >nul 2>nul && set "BIZIT_START_PYTHON=py -3.14"

:run
%BIZIT_START_PYTHON% -m %BIZIT_START_MODULE% %*
exit /b %errorlevel%
