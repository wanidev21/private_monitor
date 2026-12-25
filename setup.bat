@echo off
rem PC Monitor one-click setup: double-click this file.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set RC=%errorlevel%
if /i not "%~1"=="/nopause" pause
exit /b %RC%
