@echo off
chcp 65001 >nul
title SmartClass - Local Hotspot Attendance Gateway
cd /d "%~dp0"

REM Set your permanent Render Cloud URL below (or override via SMARTCLASS_CLOUD_URL env var):
if "%SMARTCLASS_CLOUD_URL%"=="" set SMARTCLASS_CLOUD_URL=https://ariel-smartclass.onrender.com
if "%SMARTCLASS_GATEWAY_PORT%"=="" set SMARTCLASS_GATEWAY_PORT=8765

echo ======================================================================
echo   SmartClass - Local Hotspot Attendance Gateway (Lecturer Mode)
echo ======================================================================
echo   1. Make sure Windows Mobile Hotspot is turned ON.
echo   2. Opening Cloud Portal: %SMARTCLASS_CLOUD_URL%
echo   3. When attendance is done, click "Close & Stop Gateway" in browser.
echo ======================================================================
echo.

start "" "%SMARTCLASS_CLOUD_URL%"
python -m app.hotspot_gateway
