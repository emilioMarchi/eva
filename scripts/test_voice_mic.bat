@echo off
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -u "scripts\test_voice_mic.py"
) else (
  python -u "scripts\test_voice_mic.py"
)
pause
