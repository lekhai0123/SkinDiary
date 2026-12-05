@echo off
powershell.exe -NoProfile -File "%~dp0server\infra\copy-pgadmin-password.ps1"
pause
