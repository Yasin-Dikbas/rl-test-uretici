@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.venvs\rltest"
set "PYTHONPATH=%~dp0src;%~dp0games"
py -3.12 -m venv "%VENV%" || python -m venv "%VENV%"
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (echo Kurulum basarisiz.) else (echo Kurulum tamamlandi.)
pause
