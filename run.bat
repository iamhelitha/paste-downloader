@echo off
title Paste Downloader
color 0A

echo ============================================
echo   Paste Downloader - One Click Run
echo ============================================
echo.

:: Check for Python
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo.
    echo Download Python from: https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    echo.
    pause
    exit /b 1
)

echo [OK] Python found.

:: Install dependencies
echo [..] Installing dependencies...
python -m pip install --quiet --upgrade -r "%~dp0requirements.txt" >nul 2>&1
if %errorlevel% neq 0 (
    echo [WARN] pip install had issues, trying anyway...
) else (
    echo [OK] Dependencies ready.
)

echo.
echo Launching downloader...
echo.

:: Run the script from the same directory as this .bat
python "%~dp0paste_downloader.py"

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Script exited with an error.
    pause
)
