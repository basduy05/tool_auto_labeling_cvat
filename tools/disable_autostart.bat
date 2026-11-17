@echo off
setlocal
cd /d "%~dp0.."

title AutoCVAT - Tat Tu Khoi Dong Cung Windows
color 0C

set "STARTUP_FOLDER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS_FILE=%STARTUP_FOLDER%\AutoCVAT_Silent_Startup.vbs"
set "CMD_FILE=%STARTUP_FOLDER%\AutoCVAT_AutoStart.cmd"

if exist "%VBS_FILE%" (
    del /f /q "%VBS_FILE%"
    echo [OK] Da xoa file khoi dong chay an %VBS_FILE%
)

if exist "%CMD_FILE%" (
    del /f /q "%CMD_FILE%"
    echo [OK] Da xoa file khoi dong %CMD_FILE%
)

echo [OK] Da tat tinh nang tu dong khoi dong Server cung Windows.
pause
