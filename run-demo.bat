@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-demo.ps1"
set "RUN_DEMO_EXIT=%ERRORLEVEL%"
if not "%RUN_DEMO_EXIT%"=="0" echo Demo launcher exited with code %RUN_DEMO_EXIT%.
echo.
pause
exit /b %RUN_DEMO_EXIT%
