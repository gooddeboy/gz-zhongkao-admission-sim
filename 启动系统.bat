@echo off
chcp 936 >nul
title 中考录取模拟系统
cd /d "%~dp0"

set "PYTHON="
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if not defined PYTHON (
    python --version >nul 2>nul
    if not errorlevel 1 set "PYTHON=python"
)
if not defined PYTHON (
    py -3 --version >nul 2>nul
    if not errorlevel 1 set "PYTHON=py -3"
)
if not defined PYTHON (
    echo.
    echo 未找到可用的 Python，请先安装 Python 3.10 及以上版本，
    echo 安装时勾选 Add Python to PATH，或先在项目目录创建 .venv。
    echo.
    pause
    exit /b 1
)

netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if not errorlevel 1 (
    echo.
    echo 服务已经在运行，正在打开浏览器...
    start "" http://127.0.0.1:8000
    echo.
    pause
    exit /b 0
)

echo ============================================================
echo   简化广州中考公办高中录取模拟系统
echo.
echo   启动后请用浏览器打开：http://127.0.0.1:8000
echo   保持此窗口打开；关闭窗口即可停止服务。
echo ============================================================
echo.

%PYTHON% run.py

echo.
echo 服务已停止。按任意键关闭窗口。
pause
