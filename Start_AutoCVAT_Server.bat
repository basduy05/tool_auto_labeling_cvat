@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title AutoCVAT AI Backend Server (Team A-005 Crack The Egg)
color 0E

echo =====================================================================
echo    AUTOCVAT AI BACKEND SERVER - TEAM A-005 CRACK THE EGG
echo =====================================================================
echo.

:: 1. Kiem tra va lua chon trinh thong dich Python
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
    echo Vui long chay file tools\windows\Install_AutoCVAT.bat de duoc huong dan cai dat!
    echo =====================================================================
    echo.
    pause
    exit /b 1
)

:: 2. Kiem tra xem thu vien fastapi/ultralytics da duoc cai dat chua
%PYTHON_CMD% -c "import fastapi, ultralytics" >nul 2>&1
if %errorlevel% neq 0 (
    color 0B
    echo.
    echo =====================================================================
    echo [THONG BAO] Phat hien chua cai dat cac thu vien AI nhu fastapi, ultralytics...
    echo He thong se tu dong khoi chay trinh cai dat tools\windows\Install_AutoCVAT.bat ngay!
    echo =====================================================================
    echo.
    call "tools\windows\Install_AutoCVAT.bat"
    if exist "venv\Scripts\python.exe" (
        set PYTHON_CMD="venv\Scripts\python.exe"
    )
)

:: 3. Tu dong dang ky giao thuc 1-Click vao Windows Registry
if exist "tools\register_protocol.py" (
    %PYTHON_CMD% tools\register_protocol.py >nul 2>&1
)

:: 4. Khoi dong server
color 0E
echo.
echo [START] Dang khoi chay nen tren http://127.0.0.1:5000 ...
echo [NOTE] Xem nhat ky tai scratch\autocvat_server.log.
echo.

%PYTHON_CMD% server.py -d

if %errorlevel% neq 0 (
    color 0C
    echo.
    echo =====================================================================
    echo [ERROR] Server da thoat voi ma loi: %errorlevel%
    echo Neu can tro giup, hay nhap dup chay lai file tools\windows\Install_AutoCVAT.bat.
    echo =====================================================================
    echo.
    pause
)
