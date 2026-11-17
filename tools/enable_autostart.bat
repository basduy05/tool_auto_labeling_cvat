@echo off
setlocal
cd /d "%~dp0.."

title AutoCVAT - Bat Tu Khoi Dong Cung Windows
color 0A

echo =====================================================================
echo    BAT TU DONG KHOI DONG AUTOCVAT SERVER CUNG WINDOWS
echo =====================================================================
echo.

set "STARTUP_FOLDER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "CMD_FILE=%STARTUP_FOLDER%\AutoCVAT_AutoStart.cmd"

echo Dang tao file khoi dong tai:
echo %CMD_FILE%
echo.

(
    echo @echo off
    echo cd /d "%~dp0"
    echo start "" "Start_AutoCVAT_Server.bat"
) > "%CMD_FILE%"

if exist "%CMD_FILE%" (
    echo [OK] DA BAT THANH CONG!
    echo Tu bay gio, moi khi ban mo may tinh Windows, Server AutoCVAT
    echo se tu dong chay ngam tren port 5000 ma ban khong can bat thu cong!
) else (
    echo [LOI] Khong the tao file trong thu muc Startup.
)

echo.
pause
