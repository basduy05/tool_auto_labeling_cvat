@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0.."
set "BASE_DIR=%CD%"

title AutoCVAT - Bat Tu Khoi Dong Ngam Cung Windows
color 0A

echo =====================================================================
echo    BAT TU DONG KHOI DONG AUTOCVAT SERVER CUNG WINDOWS (CHAY AN)
echo =====================================================================
echo.

set "STARTUP_FOLDER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS_FILE=%STARTUP_FOLDER%\AutoCVAT_Silent_Startup.vbs"
set "OLD_CMD=%STARTUP_FOLDER%\AutoCVAT_AutoStart.cmd"

if exist "%OLD_CMD%" del /f /q "%OLD_CMD%" >nul 2>&1

echo Dang tao file khoi dong chay an tai:
echo %VBS_FILE%
echo.

(
    echo Set WshShell = CreateObject^("WScript.Shell"^)
    echo WshShell.CurrentDirectory = "%BASE_DIR%"
    echo WshShell.Run Chr^(34^) ^& "%BASE_DIR%\Start_AutoCVAT_Silent.vbs" ^& Chr^(34^), 0, False
) > "%VBS_FILE%"

:: Dang ky giao thuc autocvat://
if exist "tools\register_protocol.py" (
    echo Dang dang ky giao thuc mo nhanh autocvat://...
    if exist "venv\Scripts\python.exe" (
        "venv\Scripts\python.exe" "tools\register_protocol.py"
    ) else (
        python "tools\register_protocol.py" >nul 2>&1
    )
)

if exist "%VBS_FILE%" (
    echo.
    echo =====================================================================
    echo [OK] DA BAT TU KHOI DONG THANH CONG!
    echo Tu bay gio, moi khi ban mo may tinh Windows, Server AutoCVAT
    echo se tu dong chay ngam tren port 5000 (khong co cua so den lam phien).
    echo Khi ban mo CVAT tren trinh duyet la co the su dung ngay lap tuc!
    echo =====================================================================
) else (
    echo [LOI] Khong the tao file trong thu muc Startup.
)

echo.
pause
