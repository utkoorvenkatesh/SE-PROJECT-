@echo off
rem Double-click to start FinCycle. Optional: run.bat -Port 8010
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
pause
