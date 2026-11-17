@echo off
setlocal
cd /d "%~dp0.."

title Register AutoCVAT Protocol 1-Click
color 0A

echo =====================================================================
echo    REGISTER AUTOCVAT:// PROTOCOL FOR WINDOWS 1-CLICK LAUNCH
echo =====================================================================
echo.

python tools\register_protocol.py

echo.
echo Setup finished.
timeout /t 5 >nul
