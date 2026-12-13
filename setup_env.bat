@echo off
cd /d "%~dp0"
call start.bat --init-env
if errorlevel 1 exit /b %errorlevel%
notepad .env
