@echo off
setlocal

cd /d "%~dp0"

if exist "%~dp0packaging\startup_upgrade_guard.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0packaging\startup_upgrade_guard.ps1" -CurrentDir "%~dp0"
    if errorlevel 1 (
        echo.
        pause
        exit /b 1
    )
)

if "%HOST%"=="" set "HOST=0.0.0.0"
if "%PORT%"=="" set "PORT=8000"

set "BROWSER_HOST=%HOST%"
if "%BROWSER_HOST%"=="0.0.0.0" set "BROWSER_HOST=127.0.0.1"
if "%BROWSER_HOST%"=="::" set "BROWSER_HOST=127.0.0.1"
set "APP_URL=http://%BROWSER_HOST%:%PORT%"
set "HEALTH_URL=%APP_URL%/health"

echo.
echo ========================================
echo Elevator Monitor - Launch System
echo ========================================
echo [INFO] Starting local service. Keep this window open.
echo [INFO] The browser will open after the service is ready.
echo [INFO] If it does not open, visit:
echo        %APP_URL%
echo [INFO] Health check:
echo        %HEALTH_URL%
echo.

set "BACKEND_ALREADY_HEALTHY=0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch { exit 1 }; exit 1"
if not errorlevel 1 (
    set "BACKEND_ALREADY_HEALTHY=1"
    echo [INFO] Backend already healthy. Opening existing service:
    echo        %APP_URL%
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process '%APP_URL%'"
    set "BACKEND_WATCH_EXISTING=1"
    set "BACKEND_OPEN_EXISTING=0"
)

if "%BACKEND_ALREADY_HEALTHY%"=="1" goto after_port_pick
set "REQUESTED_PORT=%PORT%"
set "AVAILABLE_PORT="
for /f "delims=" %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "$start=[int]$env:PORT; $end=$start+50; for ($p=$start; $p -le $end; $p++) { $listener=$null; try { $listener=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $p); $listener.Start(); Write-Output $p; exit 0 } catch { } finally { if ($null -ne $listener) { $listener.Stop() } } }; exit 1"') do set "AVAILABLE_PORT=%%P"
if "%AVAILABLE_PORT%"=="" (
    echo [FAIL] No available localhost port found from %REQUESTED_PORT%.
    pause
    exit /b 1
)
set "PORT=%AVAILABLE_PORT%"
if not "%PORT%"=="%REQUESTED_PORT%" (
    echo [WARN] Requested port %REQUESTED_PORT% is unavailable. Using %PORT%.
)
set "APP_URL=http://%BROWSER_HOST%:%PORT%"
set "HEALTH_URL=%APP_URL%/health"
:after_port_pick

if not "%BACKEND_ALREADY_HEALTHY%"=="1" start "" /min powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "$url='%APP_URL%'; $health='%HEALTH_URL%'; $deadline=(Get-Date).AddSeconds(180); while ((Get-Date) -lt $deadline) { try { $r=Invoke-WebRequest -UseBasicParsing -Uri $health -TimeoutSec 2; if ($r.StatusCode -eq 200) { Start-Process $url; exit 0 } } catch { Start-Sleep -Milliseconds 800 } }; exit 1"

call deploy\windows\start_backend.bat
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo [FAIL] System service stopped or failed to start. Exit code: %EXIT_CODE%
) else (
    echo [INFO] System service stopped.
)
echo [INFO] If the browser did not open, visit:
echo        %APP_URL%
echo.
pause
exit /b %EXIT_CODE%
