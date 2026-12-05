@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-cloudflare-tunnel.ps1"
if errorlevel 1 (
  echo.
  echo Cloudflare tunnel did not start. Read the error above.
  pause
)
endlocal
