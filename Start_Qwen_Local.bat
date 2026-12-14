@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "PYTHON_CMD=python"
if exist "..\autocvat_env\venv\Scripts\python.exe" set "PYTHON_CMD=..\autocvat_env\venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PYTHON_CMD=.venv\Scripts\python.exe"
if exist "venv\Scripts\python.exe" set "PYTHON_CMD=venv\Scripts\python.exe"
if exist ".venv-ace\Scripts\python.exe" set "PYTHON_CMD=.venv-ace\Scripts\python.exe"
"%PYTHON_CMD%" tools\start_qwen_local.py
if errorlevel 1 pause
