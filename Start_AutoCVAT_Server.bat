@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title AutoCVAT AI Backend Server (Team A-005 Crack The Egg)
color 0E

echo =====================================================================
echo    AUTOCVAT AI BACKEND SERVER - TEAM A-005 CRACK THE EGG
echo =====================================================================
echo.

:: 1. Kiem tra xem Server da dang chay tren port 5000 chua
netstat -ano | findstr :5000 | findstr LISTENING >nul
if %errorlevel% equ 0 (
    powershell -Command "try { $r = Invoke-RestMethod -Uri 'http://127.0.0.1:5000/health' -TimeoutSec 1; exit 0 } catch { exit 1 }" >nul 2>&1
    if !errorlevel! equ 0 (
        color 0A
        echo [INFO] AutoCVAT Server DANG CHAY va san sang tren port 5000!
        ping 127.0.0.1 -n 3 >nul 2>&1
        exit /b 0
    ) else (
        echo [CANH BAO] Cong 5000 dang bi chiem boi tien trinh cu. Dang khoi dong lai...
        for /f "tokens=5" %%a in ('netstat -ano ^| findstr :5000 ^| findstr LISTENING') do taskkill /f /pid %%a >nul 2>&1
        ping 127.0.0.1 -n 2 >nul 2>&1
    )
)

:: 2. Kiem tra va lua chon trinh thong dich Python
set PYTHON_CMD=
if exist "venv\Scripts\python.exe" (
    set PYTHON_CMD="venv\Scripts\python.exe"
    echo [ENV] Su dung moi truong ao: venv
) else if exist ".venv\Scripts\python.exe" (
    set PYTHON_CMD=".venv\Scripts\python.exe"
    echo [ENV] Su dung moi truong ao: .venv
) else (
    :: Kiem tra xem may da co Python he thong chua
    python --version >nul 2>&1
    if !errorlevel! equ 0 (
        set PYTHON_CMD=python
        echo [ENV] Su dung Python he thong
    ) else (
        py --version >nul 2>&1
        if !errorlevel! equ 0 (
            set PYTHON_CMD=py
            echo [ENV] Su dung Python he thong - py
        )
    )
)

:: Neu khong tim thay bat ky Python nao
if "%PYTHON_CMD%"=="" (
    color 0C
    echo =====================================================================
    echo [LOI] KHONG TIM THAY PYTHON TREN MAY CUA BAN!
    echo =====================================================================
    echo May ban chua cai Python hoac chua tich chon Add python.exe to PATH.
    echo Vui long chay file Install_AutoCVAT.bat de duoc huong dan cai dat!
    echo =====================================================================
    echo.
    pause
    exit /b 1
)

:: 3. Kiem tra xem thu vien fastapi/ultralytics da duoc cai dat chua
%PYTHON_CMD% -c "import fastapi, ultralytics" >nul 2>&1
if %errorlevel% neq 0 (
    color 0B
    echo.
    echo =====================================================================
    echo [THONG BAO] Phat hien chua cai dat cac thu vien AI nhu fastapi, ultralytics...
    echo He thong se tu dong khoi chay trinh cai dat Install_AutoCVAT.bat ngay!
    echo =====================================================================
    echo.
    call Install_AutoCVAT.bat
    if exist "venv\Scripts\python.exe" (
        set PYTHON_CMD="venv\Scripts\python.exe"
    )
)

:: 4. Tu dong dang ky giao thuc 1-Click vao Windows Registry
if exist "tools\register_protocol.py" (
    %PYTHON_CMD% tools\register_protocol.py >nul 2>&1
)

:: 5. Khoi dong server
color 0E
echo.
echo [START] Dang khoi chay server.py tren http://127.0.0.1:5000 ...
echo [NOTE] Hay giu nguyen cua so nay trong suot qua trinh gan nhan tren CVAT.
echo.

%PYTHON_CMD% server.py

if %errorlevel% neq 0 (
    color 0C
    echo.
    echo =====================================================================
    echo [ERROR] Server da thoat voi ma loi: %errorlevel%
    echo Neu can tro giup, hay nhap dup chay lai file Install_AutoCVAT.bat.
    echo =====================================================================
    echo.
    pause
)
