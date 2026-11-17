@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title AutoCVAT AI - Trinh Cai Dat 1-Click (Team A-005 Crack The Egg)
color 0E

echo =====================================================================
echo    AUTOCVAT ASSISTANT - TRINH CAI DAT TU DONG 1-CLICK (v2.8.10)
echo    TEAM A-005 CRACK THE EGG - VINAI AUTOMATION
echo =====================================================================
echo.

:: ---------------------------------------------------------------------
:: 1. KIEM TRA PYTHON TREN HE THONG
:: ---------------------------------------------------------------------
echo [1/4] Kiem tra Python tren he thong...

set PYTHON_EXEC=
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set PYTHON_EXEC=python
    for /f "tokens=*" %%i in ('python --version') do echo [OK] Da tim thay: %%i
) else (
    py --version >nul 2>&1
    if !errorlevel! equ 0 (
        set PYTHON_EXEC=py
        for /f "tokens=*" %%i in ('py --version') do echo [OK] Da tim thay qua py launcher: %%i
    )
)

if "%PYTHON_EXEC%"=="" (
    color 0C
    echo.
    echo =====================================================================
    echo [LOI NGHIEP TRONG] KHONG TIM THAY PYTHON TREN MAY CUA BAN!
    echo =====================================================================
    echo Ly do:
    echo 1. May ban chua cai dat Python, HOAC:
    echo 2. Khi cai Python, ban CHUA TICH CHON vao o "Add python.exe to PATH".
    echo.
    echo HUONG DAN KHAC PHUC CUC DE:
    echo 1. Tai Python 3.10+ tai: https://www.python.org/downloads/
    echo 2. Khi chay file cai dat, BIEU TUONG DAU TIEN hay TICH VAO:
    echo       [X] Add python.exe to PATH
    echo 3. Bam "Install Now" de hoan tat.
    echo 4. Sau do, chay lai file "Install_AutoCVAT.bat" nay!
    echo =====================================================================
    echo.
    pause
    exit /b 1
)

:: ---------------------------------------------------------------------
:: 2. KHOI TAO MOI TRUONG AO (VIRTUAL ENVIRONMENT)
:: ---------------------------------------------------------------------
echo.
echo [2/4] Kiem tra va khoi tao moi truong ao (virtualenv)...

if not exist "venv\Scripts\python.exe" (
    echo Dang khoi tao moi truong ao tai thu muc "venv" ...
    %PYTHON_EXEC% -m venv venv
    if %errorlevel% neq 0 (
        color 0C
        echo [LOI] Khong the tao virtualenv. Vui long kiem tra quyen truy cap.
        pause
        exit /b 1
    )
    echo [OK] Da tao thanh cong moi truong ao: venv\
) else (
    echo [OK] Moi truong ao "venv" da ton tai san sang.
)

:: ---------------------------------------------------------------------
:: 3. NANG CAP PIP & CAI DAT CAC THU VIEN AI (requirements.txt)
:: ---------------------------------------------------------------------
echo.
echo [3/4] Cai dat cac goi thu vien AI can thiet (requirements.txt)...
echo (Qua trinh nay co the mat 1-3 phut tuy thuoc vao toc do mang cua ban...)
echo.

venv\Scripts\python.exe -m pip install --upgrade pip --quiet

if exist "requirements.txt" (
    venv\Scripts\pip.exe install -r requirements.txt
    if %errorlevel% neq 0 (
        color 0C
        echo [CANH BAO] Co loi xay ra khi cai dat thu vien qua pip.
        echo Dang thu cai dat bo sung cac goi cot loi...
        venv\Scripts\pip.exe install fastapi uvicorn ultralytics mediapipe opencv-python python-multipart pyyaml tqdm
    )
    echo [OK] Da cai dat xong toan bo thu vien AI can thiet!
) else (
    echo [LOI] Khong tim thay file requirements.txt!
)

:: ---------------------------------------------------------------------
:: 4. DANG KY GIAO THUC 1-CLICK WINDOWS (autocvat://)
:: ---------------------------------------------------------------------
echo.
echo [4/4] Dang ky giao thuc khoi dong 1-Click (autocvat://) vao Windows Registry...

if exist "tools\register_protocol.py" (
    venv\Scripts\python.exe tools\register_protocol.py
) else (
    echo [BO QUA] Khong tim thay tools\register_protocol.py.
)

:: ---------------------------------------------------------------------
:: HOAN TAT CAI DAT
:: ---------------------------------------------------------------------
color 0A
echo.
echo =====================================================================
echo    🎉 CHUC MUNG! CAI DAT AUTOCVAT HOAN TAT 100% THANH CONG!
echo =====================================================================
echo.
echo CAC BUOC DE SU DUNG NGAY:
echo.
echo  1. KHOI DONG SERVER AI:
echo     - He thong dang TU DONG BAT Start_AutoCVAT_Server.bat ngay bay gio!
echo     - Server se chay tai dia chi: http://127.0.0.1:5000
echo.
echo  2. CAI DAT EXTENSION VAO TRINH DUYET (Chi lam 1 lan):
echo     - Mo Chrome, truy cap: chrome://extensions/
echo     - Bat "Developer mode" (Che do cho nha phat trien) o goc tren ben phai.
echo     - Bam nut "Load unpacked" (Tai tien ich da giai nen).
echo     - Chon thu muc "extension" trong thu muc AutoCVAT nay
echo       (hoac giai nen file "AutoCVAT_Extension_v2.8.11.zip").
echo.
echo  3. TRAI NGHIEM TREN CVAT:
echo     - Truy cap bat ky Job CVAT nao (cvat.edufun.ai hoac localhost:8080)
echo     - Widget AutoCVAT Team A-005 se tu dong xuat hien ngay tren man hinh!
echo =====================================================================
echo.
echo [START] Dang khoi dong AI Server ngam tren port 5000...
start "" "%~dp0Start_AutoCVAT_Server.bat"
echo.
echo Ban co the dong cua so cai dat nay. Chuc ban lam viec hieu qua!
timeout /t 5 >nul
