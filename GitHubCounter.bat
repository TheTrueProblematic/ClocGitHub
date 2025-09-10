@echo off
setlocal enabledelayedexpansion
REM GitHubCounter.bat - runs the Python bot and installs a daily task at 5:30 AM

REM Resolve folder of this script
set "SCRIPT_DIR=%~dp0"
REM Trim trailing backslash if present is fine to keep
set "PY=%SCRIPT_DIR%GitHubCounter.py"

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
  echo Python not found in PATH. Install Python 3 and try again.
  exit /b 1
)

REM Create or update the scheduled task to run this bat once daily at 5:30
set "TR=cmd /c \"cd /d \"%SCRIPT_DIR%\" && \"%SCRIPT_DIR%GitHubCounter.bat\" -once\""
schtasks /Create /F /SC DAILY /ST 05:30 /TN "GitHubCounter" /TR "%TR%" /RL LIMITED >nul 2>&1

if /I "%1"=="-once" (
  echo Running GitHubCounter now...
  python "%PY%"
  exit /b %ERRORLEVEL%
)

REM Default behavior when double clicked: run now and ensure the task exists
echo Running GitHubCounter now and ensuring daily schedule at 05:30 AM...
python "%PY%"
echo Done.
exit /b %ERRORLEVEL%
