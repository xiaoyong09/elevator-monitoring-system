@echo off
setlocal

cd /d "%~dp0\..\..\frontend"

echo ========================================
echo Elevator Monitor - Build Frontend
echo ========================================
echo.

where npm >nul 2>nul
if errorlevel 1 (
    echo [FAIL] npm was not found. Install Node.js first.
    exit /b 1
)

if not exist "node_modules" (
    echo [1/2] Installing frontend dependencies...
    call npm install
    if errorlevel 1 exit /b 1
)

echo [2/2] Running frontend build...
call npm run build
if errorlevel 1 exit /b 1

echo.
echo [OK] Frontend build completed.
exit /b 0
