@echo off
setlocal

cd /d "%~dp0\..\.."

echo ========================================
echo Elevator Monitor - Build Portable EXE
echo ========================================
echo.

if "%PYTHON_EXE%"=="" set "PYTHON_EXE=python"

"%PYTHON_EXE%" --version >nul 2>nul
if not errorlevel 1 goto python_ready
echo [FAIL] Python is unavailable or broken.
echo [INFO] Selected interpreter: "%PYTHON_EXE%"
exit /b 1
:python_ready

if not exist "frontend\dist\index.html" (
    echo [INFO] Frontend build not found. Building now...
    call deploy\windows\build_frontend.bat
    if errorlevel 1 exit /b 1
)

"%PYTHON_EXE%" -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo [FAIL] PyInstaller is not installed in the current Python environment.
    echo [INFO] Install it on the build machine with:
    echo        python -m pip install pyinstaller
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "deploy\windows\prepare_release_config.ps1"
if errorlevel 1 exit /b 1

if exist "build\portable-exe" rmdir /s /q "build\portable-exe"
if exist "dist\ElevatorMonitor" rmdir /s /q "dist\ElevatorMonitor"
if exist "dist\ElevatorMonitor-win-x64-portable.zip" del /q "dist\ElevatorMonitor-win-x64-portable.zip"

set "PYINSTALLER_CONFIG_DIR=%CD%\build\portable-exe\pyinstaller"

"%PYTHON_EXE%" -m PyInstaller packaging\portable_exe.spec --noconfirm --distpath dist --workpath build\portable-exe\work --clean
if errorlevel 1 exit /b 1

if not exist "dist\ElevatorMonitor\ElevatorMonitor.exe" (
    echo [FAIL] Portable EXE build finished without ElevatorMonitor.exe
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "deploy\windows\finalize_portable_package.ps1"
if errorlevel 1 exit /b 1

echo.
echo [OK] Portable build completed.
echo [INFO] Folder: dist\ElevatorMonitor
echo [INFO] Zip:    dist\ElevatorMonitor-win-x64-portable.zip
exit /b 0
