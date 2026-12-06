@echo off
setlocal

cd /d "%~dp0\..\.."

if "%PYTHON_EXE%"=="" (
    if exist ".venv\Scripts\python.exe" (
        set "PYTHON_EXE=.venv\Scripts\python.exe"
    ) else (
        set "PYTHON_EXE=python"
    )
)

echo ========================================
echo Elevator Monitor - Environment Check
echo ========================================
echo.

if "%PYTHON_EXE%"=="python" (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [FAIL] Python was not found. Install Python 3.10 or newer.
        exit /b 1
    )
) else (
    if not exist "%PYTHON_EXE%" (
        echo [FAIL] Python was not found: %PYTHON_EXE%
        exit /b 1
    )
)

"%PYTHON_EXE%" --version
if not errorlevel 1 goto python_ready
echo [FAIL] Python exists but cannot start.
echo [INFO] Selected interpreter: "%PYTHON_EXE%"
echo [INFO] Recreate .venv or set PYTHON_EXE to a working interpreter.
exit /b 1
:python_ready
echo [INFO] Python executable: %PYTHON_EXE%

where node >nul 2>nul
if errorlevel 1 (
    echo [FAIL] Node.js was not found. Install Node.js 18 or newer.
    exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
    echo [FAIL] npm was not found. Check your Node.js installation.
    exit /b 1
)

node --version
npm --version

"%PYTHON_EXE%" -c "import fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
    echo [FAIL] Python packages are missing. Run:
    echo     pip install -r requirements.txt
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [INFO] Frontend dependencies are missing. Run:
    echo     cd frontend ^&^& npm install
)

if not exist "frontend\dist\index.html" (
    echo [INFO] Frontend build is missing. Run:
    echo     deploy\windows\build_frontend.bat
)

if not exist "data" mkdir data
if not exist "logs" mkdir logs
if not exist "config" mkdir config

echo.
echo [OK] Environment check passed.
exit /b 0
