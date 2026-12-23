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
"%VENV%\Scripts\python.exe" -m pytest -v --junitxml=reports\junit.xml
pause
