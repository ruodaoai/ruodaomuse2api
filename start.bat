@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
title Muse2API Windows

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo [ERROR] Python not found. Install Python 3.10+ and enable "Add Python to PATH".
  echo         Download: https://www.python.org/downloads/windows/
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating virtual environment .venv ...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
  )
) else (
  echo [1/3] Virtual environment ready.
)

echo [2/3] Checking dependencies ^(first run may take a few minutes^)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Dependency installation failed. Check your network and retry.
  echo         If the default index is slow, run:
  echo         .venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  pause
  exit /b 1
)

if not exist ".env" (
  copy /Y ".env.example" ".env" >nul
  echo [INFO] Created .env from .env.example
)

echo [3/3] Starting service. Close this window to stop.
echo       Admin and API addresses are printed below.
echo.
".venv\Scripts\python.exe" run.py
pause
