@echo off
REM MOVA launcher: checks the environment, then starts the dashboard.
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [MOVA] Virtual environment not found. Run:  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
  exit /b 1
)

".venv\Scripts\python.exe" scripts\check_environment.py
if errorlevel 1 (
  echo.
  echo [MOVA] Environment check failed - see the messages above. The dashboard was not started.
  exit /b 1
)

if "%MOVA_PORT%"=="" (set "MOVA_SHOW_PORT=8765") else (set "MOVA_SHOW_PORT=%MOVA_PORT%")
echo.
echo [MOVA] Starting dashboard at http://127.0.0.1:%MOVA_SHOW_PORT%  (press Ctrl+C to stop)
".venv\Scripts\python.exe" -m mova.web
endlocal
