@echo off
setlocal
set "SCRIPT=%~dp0project_manager.py"

if exist "%USERPROFILE%\miniconda3\pythonw.exe" (
  start "" "%USERPROFILE%\miniconda3\pythonw.exe" "%SCRIPT%"
  exit /b 0
)

where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 "%SCRIPT%"
  exit /b 0
)

where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%SCRIPT%"
  exit /b 0
)

echo Could not find Python with Tkinter. Install Python/Tkinter or add pythonw to PATH.
pause
exit /b 1
