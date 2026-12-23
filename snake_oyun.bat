@echo off
rem Starts the given Snake Game (compiled in memory, see calistir.ps1).
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0snake_game\calistir.ps1" -Mode oyun
