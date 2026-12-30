@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run install.bat first.
  pause
  exit /b 1
)
title STRATA - local server (browser mode)
echo STRATA running on http://127.0.0.1:8765
echo Close this window to stop.
.venv\Scripts\python -m engine.server
pause
