@echo off
chcp 936 >nul
title 桌宠 - 调试模式
cd /d "%~dp0"

set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"

echo 正在启动桌宠（关闭本窗口即退出程序）...
echo.
"%PY%" main.py
echo.
echo 程序已退出，按任意键关闭窗口。
pause >nul
