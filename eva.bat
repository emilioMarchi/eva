@echo off
setlocal
set "ROOT=%~dp0"

powershell -NoProfile -WindowStyle Hidden -Command ^
  "$root = '%ROOT%';" ^
  "Start-Process cmd -ArgumentList @('/k','title Eva - Servidor && cd /d ' + $root + ' && .\.venv\Scripts\python.exe -m src.server');" ^
  "do {" ^
  "  Start-Sleep -Seconds 1;" ^
  "  try { $ok = (Invoke-WebRequest -Uri 'http://127.0.0.1:8000/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $ok = $false }" ^
  "} while (-not $ok);" ^
  "Start-Process cmd -ArgumentList @('/k','title Eva - Cliente && cd /d ' + $root + ' && .\.venv\Scripts\python.exe main.py');"

endlocal
