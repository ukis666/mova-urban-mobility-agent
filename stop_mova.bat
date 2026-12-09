@echo off
REM MOVA shutdown: stops the dashboard (and its MCP server subprocess) listening on the MOVA port.
REM Ollama keeps running; stop it from its tray icon if you want to free the GPU memory.
setlocal
if "%MOVA_PORT%"=="" (set "MOVA_STOP_PORT=8765") else (set "MOVA_STOP_PORT=%MOVA_PORT%")
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$c = Get-NetTCPConnection -LocalPort %MOVA_STOP_PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1;" ^
  "if (-not $c) { Write-Host '[MOVA] No dashboard is listening on port %MOVA_STOP_PORT%.'; exit 0 }" ^
  "$p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue;" ^
  "if ($p -and $p.ProcessName -like 'python*') { Get-CimInstance Win32_Process -Filter \"ParentProcessId=$($p.Id)\" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Stop-Process -Id $p.Id -Force; Write-Host \"[MOVA] Stopped dashboard (PID $($p.Id)) on port %MOVA_STOP_PORT%.\" }" ^
  "else { Write-Host \"[MOVA] Port %MOVA_STOP_PORT% is used by $($p.ProcessName), not MOVA - nothing stopped.\" }"
endlocal
