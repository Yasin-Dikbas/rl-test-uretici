@echo off
chcp 65001 >nul
rem Runs the six white box tests of the Snake Game.
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0snake_game\calistir.ps1" -Mode test
pause
