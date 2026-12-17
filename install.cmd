@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>&1
if not errorlevel 1 goto useuv
if exist ".venv\Scripts\python.exe" goto deps
py -3.11 -m venv .venv
if errorlevel 1 goto failed
:deps
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
goto launch
:useuv
if exist ".venv\Scripts\python.exe" goto uvdeps
uv venv --python 3.11 .venv
if errorlevel 1 goto failed
:uvdeps
uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt
if errorlevel 1 goto failed
:launch
if /i "%~1"=="--no-launch" exit /b 0
call start.cmd
exit /b 0
:failed
echo Installation failed. Check uv or Python 3.11, and network access. See README.md.
pause
exit /b 1
