@echo off
title Gate watcher
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist venv\Scripts\python.exe (
  echo Please run "0 Install" first.
  pause
  exit /b 1
)
venv\Scripts\python gate_watch.py notify-test
echo.
pause
