@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start_pet.ps1"
if not errorlevel 1 exit /b 0
pause
exit /b 1
