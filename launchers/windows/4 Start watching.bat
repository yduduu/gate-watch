@echo off
title Gate watcher
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist venv\Scripts\python.exe (
  echo Please run "0 Install" first.
  pause
  exit /b 1
)
echo Keep this window open. You can minimise it.
:again
venv\Scripts\python gate_watch.py watch
if %errorlevel% EQU 0 goto stopped
if %errorlevel% EQU 1 goto stopped
echo It stopped unexpectedly. Starting again in 30 seconds...
timeout /t 30 /nobreak >nul
goto again
:stopped
echo.
echo NOT WATCHING ANY MORE.
pause
