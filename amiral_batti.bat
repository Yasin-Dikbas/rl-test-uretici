@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.venvs\rltest"
set "PYTHONPATH=%~dp0src;%~dp0games"
if not exist "%VENV%\Scripts\python.exe" (
  echo Once kur.bat dosyasini calistirin.
  pause
  exit /b 1
)
start "Amiral Batti Sunucu" "%VENV%\Scripts\python.exe" -m battleship.server
ping -n 3 127.0.0.1 >nul
start "" "%VENV%\Scripts\pythonw.exe" -m battleship.client
start "" "%VENV%\Scripts\pythonw.exe" -m battleship.client
