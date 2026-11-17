@echo off
setlocal
cd /d "%~dp0"

title AutoCVAT AI Backend Server (Team A-005)
color 0E

echo =====================================================================
echo    AUTOCVAT AI BACKEND SERVER - TEAM A-005 CRACK THE EGG
echo =====================================================================
echo.

:: Check if server already running on port 5000
netstat -ano | findstr :5000 | findstr LISTENING >nul
if %errorlevel% equ 0 (
    echo [INFO] AutoCVAT Server is ALREADY running on port 5000.
    echo Everything is ready.
    timeout /t 3 >nul
    exit /b 0
)

set PYTHON_CMD=python
if exist "venv\Scripts\python.exe" (
    set PYTHON_CMD="venv\Scripts\python.exe"
    echo [ENV] Using virtualenv: venv
) else if exist ".venv\Scripts\python.exe" (
    set PYTHON_CMD=".venv\Scripts\python.exe"
    echo [ENV] Using virtualenv: .venv
) else (
    echo [ENV] Using system Python
)

echo [START] Starting server.py on http://127.0.0.1:5000 ...
echo [NOTE] Keep this window open while using AutoCVAT tool on CVAT.
echo.

%PYTHON_CMD% server.py

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Server exited with code: %errorlevel%
    pause
)
