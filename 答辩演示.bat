@echo off
setlocal
cd /d "%~dp0"
set "PYTHON_CMD=python"
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_CMD=.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1 || set "PYTHON_CMD=py -3"
)
echo Small demo: http://127.0.0.1:8002/
echo Full demo:  http://127.0.0.1:8001/
echo Keep this window open. First preparation may take a minute.
start "Small demo - 17" /b %PYTHON_CMD% scripts\defense.py --preset small --port 8002 --open
%PYTHON_CMD% scripts\defense.py --preset full --port 8001 --open
if errorlevel 1 pause
