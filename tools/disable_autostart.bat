@echo off
setlocal

title AutoCVAT - Tat Tu Khoi Dong Cung Windows
color 0C

set "CMD_FILE=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\AutoCVAT_AutoStart.cmd"

if exist "%CMD_FILE%" (
    del "%CMD_FILE%"
    echo [OK] Da tat tu dong khoi dong AutoCVAT cung Windows!
) else (
    echo [INFO] Chuc nang tu khoi dong hien chua duoc bat.
)

echo.
pause
