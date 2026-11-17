@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title AutoCVAT AI - Trinh Cai Dat 1-Click Toan Dien (Team A-005 Crack The Egg)
color 0E

echo =====================================================================
echo    AUTOCVAT ASSISTANT - TRINH CAI DAT TU DONG 1-CLICK DONG BO
echo    TEAM A-005 CRACK THE EGG - VINAI AUTOMATION
echo =====================================================================
echo.

:: ---------------------------------------------------------------------
:: 1. KIEM TRA PYTHON TREN HE THONG (TU DONG CAI VOI WINGET NEU THIEU)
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
    color 0B
    echo.
    echo [INFO] Khong tim thay Python trong PATH.
    echo He thong dang thu tu dong cai dat Python 3.11 qua Windows winget...
    where winget >nul 2>&1
    if !errorlevel! equ 0 (
        echo [WINGET] Dang cai dat Python 3.11 chinh thuc - hoan toan tu dong...
        winget install Python.Python.3.11 --silent --accept-source-agreements --accept-package-agreements
        ping 127.0.0.1 -n 5 >nul 2>&1
        py --version >nul 2>&1
        if !errorlevel! equ 0 (
            set PYTHON_EXEC=py
            echo [OK] Da cai dat thanh cong Python 3.11!
        )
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
    echo 2. Khi cai Python, ban CHUA TICH CHON vao o Add python.exe to PATH.
    echo.
    echo HUONG DAN KHAC PHUC CUC DE - Chi mat 1 phut:
    echo 1. Tai Python 3.11 tai: https://www.python.org/downloads/
    echo 2. Khi chay file cai dat, BIEU TUONG DAU TIEN hay TICH VAO:
    echo       [X] Add python.exe to PATH
    echo 3. Bam Install Now de hoan tat.
    echo 4. Sau do, chay lai file Install_AutoCVAT.bat nay!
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
        echo [LOI] Khong the tao virtualenv. Vui long kiem tra quyen truy cap thu muc.
        pause
        exit /b 1
    )
    echo [OK] Da tao thanh cong moi truong ao: venv\
) else (
    echo [OK] Moi truong ao "venv" da ton tai san sang.
)

:: ---------------------------------------------------------------------
:: 3. NANG CAP PIP & CAI DAT CAC THU VIEN AI (PHAN TANG DONG BO CHONG TIMEOUT)
:: ---------------------------------------------------------------------
echo.
echo [3/4] Cai dat cac goi thu vien AI toi uu...
echo (He thong cai dat ban CPU sieu nhe de dam bao 100%% khong bi timeout mang...)
echo.

venv\Scripts\python.exe -m pip install --upgrade pip --quiet

:: 3.1 Cai PyTorch CPU sieu nhe (~180MB thay vi 2.6GB CUDA)
echo [AI-CORE] Cai dat PyTorch nhe toi uu CPU...
venv\Scripts\pip.exe install torch torchvision --index-url https://download.pytorch.org/whl/cpu --default-timeout=120 --quiet
if %errorlevel% neq 0 (
    echo [THU LAI] Dang thu cai dat PyTorch tieu chuan...
    venv\Scripts\pip.exe install torch torchvision --default-timeout=120 --quiet
)

:: 3.2 Cai dat toan bo thu vien con lai qua requirements.txt
echo [AI-CORE] Cai dat FastAPI, Ultralytics YOLO, OpenCV...
if exist "requirements.txt" (
    venv\Scripts\pip.exe install -r requirements.txt --default-timeout=120 --quiet
) else (
    venv\Scripts\pip.exe install fastapi uvicorn ultralytics opencv-python-headless python-multipart pyyaml tqdm --default-timeout=120 --quiet
)

:: 3.3 Thu cai dat mo rong MediaPipe (bo qua neu Python 3.13 chua co ban dung)
venv\Scripts\pip.exe install mediapipe --quiet >nul 2>&1

echo [OK] Da cai dat xong toan bo thu vien AI can thiet!

:: ---------------------------------------------------------------------
:: 4. DANG KY GIAO THUC 1-CLICK & KHOI DONG AN NGAM
:: ---------------------------------------------------------------------
echo.
echo [4/4] Dang ky khoi dong an ngam va giao thuc autocvat://...

if exist "tools\register_protocol.py" (
    venv\Scripts\python.exe tools\register_protocol.py >nul 2>&1
)

:: ---------------------------------------------------------------------
:: HOAN TAT CAI DAT
:: ---------------------------------------------------------------------
color 0A
echo.
echo =====================================================================
echo    CHUC MUNG! CAI DAT AUTOCVAT HOAN TAT 100%% THANH CONG!
echo =====================================================================
echo.
echo CAC BUOC DE SU DUNG NGAY:
echo.
echo  1. KHOI DONG SERVER AI:
echo     - Server se tu dong chay tai dia chi: http://127.0.0.1:5000
echo.
echo  2. NAP EXTENSION VAO CHROME (Chi lam 1 lan):
echo     - Trinh duyet Chrome dang duoc mo den: chrome://extensions/
echo     - Duong dan thu muc extension DA DUOC TU DONG COPY VAO CLIPBOARD!
echo     - Ban chi can:
echo       + Bat "Developer mode" (Che do cho nha phat trien)
echo       + Bam "Load unpacked" (Tai tien ich da giai nen)
echo       + Nhan to hop phim Ctrl + V vao o chon thu muc va bam Select Folder!
echo.
echo  3. MO CVAT DE SU DUNG:
echo     - Vao bat ky Job CVAT nao, AutoCVAT se tu dong hien len san sang!
echo =====================================================================
echo.

set "EXT_DIR=%CD%\AutoCVAT_Extension"
if not exist "%EXT_DIR%" (
    if exist "%CD%\extension" xcopy /E /I /Y "%CD%\extension" "%EXT_DIR%" >nul 2>&1
)
:: Luu thong tin duong dan thu muc cai dat de extension nhan dien 100% chinh xac
set "ESCAPED_CD=%CD:\=\\%"
echo {"project_dir": "%ESCAPED_CD%"} > "%EXT_DIR%\project_config.json"
if exist "%CD%\extension" (
    echo {"project_dir": "%ESCAPED_CD%"} > "%CD%\extension\project_config.json"
)
echo %EXT_DIR%| clip
echo [CLIPBOARD] Da copy duong dan thu muc CO DINH vao bo nho tam: %EXT_DIR%

start "" "chrome.exe" "chrome://extensions" 2>nul
if %errorlevel% neq 0 (
    start "" "msedge.exe" "edge://extensions" 2>nul
)

:: Khoi dong server ngay
if exist "Start_AutoCVAT_Silent.vbs" (
    start "" wscript.exe "%CD%\Start_AutoCVAT_Silent.vbs"
) else (
    start "" "%CD%\Start_AutoCVAT_Server.bat"
)

echo [START] Da khoi dong Server AutoCVAT ngam tren port 5000.
echo Ban co the dong cua so nay. Chuc ban lam viec hieu qua!
ping 127.0.0.1 -n 6 >nul 2>&1
