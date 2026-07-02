@echo off
setlocal EnableExtensions

cd /d "%~dp0"

set "APP_URL=http://127.0.0.1:8787/index.html"
set "VENV_DIR=.venv"
set "VENV_PY=%CD%\%VENV_DIR%\Scripts\python.exe"
set "PYTHON_CMD="

echo.
echo Argo Video Studio launcher
echo ==========================
echo Project: %CD%
echo.

where py >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=py -3"
)

if not defined PYTHON_CMD (
    where python >nul 2>nul
    if not errorlevel 1 (
        set "PYTHON_CMD=python"
    )
)

if not defined PYTHON_CMD (
    echo Python was not found.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo Make sure "Add python.exe to PATH" is checked during installation.
    echo.
    pause
    exit /b 1
)

if not exist "%VENV_PY%" (
    echo Creating virtual environment...
    %PYTHON_CMD% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo Failed to create virtual environment.
        echo.
        pause
        exit /b 1
    )

    echo Updating pip...
    "%VENV_PY%" -m pip install --upgrade pip
    if errorlevel 1 (
        echo Failed to update pip.
        echo.
        pause
        exit /b 1
    )
)

echo Installing dependencies...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Failed to install dependencies.
    echo.
    pause
    exit /b 1
)

echo.
echo Starting backend...
echo Browser will open: %APP_URL%
echo Press Ctrl+C in this window to stop the server.
echo.

start "Open Argo Video Studio" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process '%APP_URL%'"
"%VENV_PY%" server.py

echo.
echo Server stopped.
pause
