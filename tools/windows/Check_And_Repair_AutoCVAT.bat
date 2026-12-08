@echo off
cd /d "%~dp0..\.."
chcp 65001 >nul
title AutoCVAT - Tự động sửa lỗi & Thiết lập Môi trường
echo =====================================================================
echo    AUTOCVAT - HEAL & SETUP ENVIRONMENT
echo    Tự động kiểm tra thư viện, đồng bộ mã nguồn và sửa lỗi hệ thống
echo =====================================================================
echo.

python tools\self_heal_environment.py

echo.
echo Bấm phím bất kỳ để đóng cửa sổ này...
pause >nul
