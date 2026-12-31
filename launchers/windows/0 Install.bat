@echo off
title Gate watcher
cd /d "%~dp0"
set PYTHONUTF8=1
echo Installing. This can take a few minutes...
py -3 --version >nul 2>&1
if errorlevel 1 goto nopython
if not exist venv\Scripts\python.exe py -3 -m venv venv
if errorlevel 1 goto failed
venv\Scripts\python -m pip install --upgrade pip
venv\Scripts\python -m pip install --only-binary=:all: "opencv-python<5" numpy requests cryptography av
if errorlevel 1 goto failed
venv\Scripts\python -c "import cv2, av, numpy, requests, cryptography"
if errorlevel 1 goto failed
echo.
echo INSTALLED OK. Next, double-click "3 Test phones".
pause
exit /b 0
:nopython
echo.
echo Python is not installed yet. Get it from python.org, then run this again.
pause
exit /b 1
:failed
echo.
echo NOT INSTALLED. Check the message above.
pause
exit /b 1
