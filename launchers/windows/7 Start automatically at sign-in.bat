@echo off
title Gate watcher
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist venv\Scripts\python.exe (
  echo Please run "0 Install" first.
  pause
  exit /b 1
)
set "GW_DIR=%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Gate watcher.lnk'); $s.TargetPath=$env:GW_DIR+'4 Start watching.bat'; $s.WorkingDirectory=$env:GW_DIR; $s.WindowStyle=7; $s.Save()"
if errorlevel 1 (echo It did not work. Check the message above.) else (echo Done. It will start by itself after you sign in to Windows.)
pause
