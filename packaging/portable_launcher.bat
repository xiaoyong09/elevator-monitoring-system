@echo off
setlocal

cd /d "%~dp0"
chcp 65001 >nul

if exist "%~dp0startup_upgrade_guard.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0startup_upgrade_guard.ps1" -CurrentDir "%~dp0"
    if errorlevel 1 (
        echo.
        pause
        exit /b 1
    )
)

if not exist "ElevatorMonitor.exe" (
    echo [FAIL] ElevatorMonitor.exe not found in current folder.
    echo [INFO] Please keep this launcher next to ElevatorMonitor.exe.
    pause
    exit /b 1
)

if not exist "%~dp0logs" mkdir "%~dp0logs" >nul 2>nul

for /f "tokens=1-4 delims=/-. " %%a in ("%date%") do set "DATE_PART=%%a%%b%%c%%d"
for /f "tokens=1-4 delims=:., " %%a in ("%time%") do set "TIME_PART=%%a%%b%%c%%d"
set "STARTUP_LOG=%~dp0logs\startup-%DATE_PART%-%TIME_PART%.log"

echo [INFO] Starting ElevatorMonitor.exe...
echo [INFO] Startup log: %STARTUP_LOG%
echo [INFO] Keep this window open while the system is running.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "& { $ErrorActionPreference = 'Continue'; & '%~dp0ElevatorMonitor.exe' 2>&1 | Tee-Object -FilePath '%STARTUP_LOG%'; exit $LASTEXITCODE }"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [FAIL] ElevatorMonitor.exe exited with code %EXIT_CODE%.
    echo [INFO] Send this file back for troubleshooting:
    echo        %STARTUP_LOG%
    echo.
    pause
    exit /b %EXIT_CODE%
)

echo.
echo [INFO] ElevatorMonitor.exe stopped.
echo [INFO] Startup log: %STARTUP_LOG%
pause
exit /b 0
