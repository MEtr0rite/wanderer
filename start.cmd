@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Please run install.cmd first. See README.md for manual setup.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -B -X utf8 player.py
