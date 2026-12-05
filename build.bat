@echo off
cd /d "%~dp0"
title Building Paste Downloader
color 0E

echo ============================================
echo   Building Paste Downloader (.exe)
echo ============================================
echo.

:: Check for Python
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Download from: https://www.python.org/downloads/
    echo Check "Add Python to PATH" during install.
    pause
    exit /b 1
)
echo [OK] Python found.

:: Install build dependencies
echo [..] Installing dependencies (this may take a minute)...
python -m pip install --quiet --upgrade requests cryptography pyinstaller >nul 2>&1
if %errorlevel% neq 0 (
    echo [WARN] Some pip installs had warnings, continuing...
) else (
    echo [OK] Dependencies installed.
)

echo.
echo [..] Building executable...
echo.

:: Build with PyInstaller
python -m PyInstaller ^
    --onefile ^
    --noconsole ^
    --name "Paste Downloader" ^
    --clean ^
    --noconfirm ^
    "%~dp0paste_downloader.py"

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Build failed. Check the output above for details.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   BUILD COMPLETE
echo ============================================
echo.
echo   Your .exe is at:
echo   %~dp0dist\Paste Downloader.exe
echo.
echo   You can copy it anywhere and run it.
echo   No Python needed to run the .exe.
echo ============================================
echo.

:: Copy exe next to this script for convenience
copy "dist\Paste Downloader.exe" "%~dp0Paste Downloader.exe" >nul 2>&1
if %errorlevel% equ 0 (
    echo   Also copied to: %~dp0Paste Downloader.exe
    echo.
)

pause
