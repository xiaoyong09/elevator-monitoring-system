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

if "%HOST%"=="" set HOST=0.0.0.0
if "%PORT%"=="" set PORT=8000
if "%BACKEND_AUTO_RESTART%"=="" set BACKEND_AUTO_RESTART=0
if "%BACKEND_WATCH_EXISTING%"=="" set BACKEND_WATCH_EXISTING=0
if "%BACKEND_OPEN_EXISTING%"=="" set BACKEND_OPEN_EXISTING=1
if "%ELEVATOR_MONITOR_ALLOW_OPEN_WRITE%"=="1" echo [WARN] Development open-write mode is enabled by explicit ELEVATOR_MONITOR_ALLOW_OPEN_WRITE=1.

set "BROWSER_HOST=%HOST%"
if "%BROWSER_HOST%"=="0.0.0.0" set "BROWSER_HOST=127.0.0.1"
if "%BROWSER_HOST%"=="::" set "BROWSER_HOST=127.0.0.1"
set "APP_URL=http://%BROWSER_HOST%:%PORT%"
set "HEALTH_URL=%APP_URL%/health"

powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch { exit 1 }; exit 1"
if not errorlevel 1 (
    echo [INFO] Backend already healthy. Opening existing service:
    echo        %APP_URL%
    if not "%BACKEND_OPEN_EXISTING%"=="0" powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process '%APP_URL%'"
    if "%BACKEND_WATCH_EXISTING%"=="1" goto watch_existing_backend
    exit /b 0
)

set "REQUESTED_PORT=%PORT%"
set "AVAILABLE_PORT="
for /f "delims=" %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "$start=[int]$env:PORT; $end=$start+50; for ($p=$start; $p -le $end; $p++) { $listener=$null; try { $listener=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $p); $listener.Start(); Write-Output $p; exit 0 } catch { } finally { if ($null -ne $listener) { $listener.Stop() } } }; exit 1"') do set "AVAILABLE_PORT=%%P"
if "%AVAILABLE_PORT%"=="" (
    echo [FAIL] No available localhost port found from %REQUESTED_PORT%.
    exit /b 1
)
set "PORT=%AVAILABLE_PORT%"
if not "%PORT%"=="%REQUESTED_PORT%" (
    echo [WARN] Requested port %REQUESTED_PORT% is unavailable. Using %PORT%.
)
set "APP_URL=http://%BROWSER_HOST%:%PORT%"
set "HEALTH_URL=%APP_URL%/health"

goto prepare_backend

:watch_existing_backend
if not "%BACKEND_WATCH_EXISTING%"=="1" goto backend_loop
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch { exit 1 }; exit 1"
if errorlevel 1 (
    echo.
    echo [WARN] Existing backend health check failed. Taking over the backend process.
    goto prepare_backend
)
timeout /t 5 /nobreak >nul
goto watch_existing_backend

:prepare_backend
call deploy\windows\check_env.bat
if errorlevel 1 exit /b 1

if not exist "frontend\dist\index.html" (
    echo [INFO] Frontend build not found. Building now...
    call deploy\windows\build_frontend.bat
    if errorlevel 1 exit /b 1
)

echo.
echo ========================================
echo Elevator Monitor - Start Backend
echo ========================================
echo URL:    http://localhost:%PORT%
echo Health: http://localhost:%PORT%/health
echo Docs:   http://localhost:%PORT%/docs
echo.
echo Press Ctrl+C to stop the service.
echo.

:backend_loop
"%PYTHON_EXE%" -m uvicorn backend.main:app --host %HOST% --port %PORT%
set "BACKEND_EXIT_CODE=%ERRORLEVEL%"

if "%BACKEND_EXIT_CODE%"=="-1073741510" exit /b %BACKEND_EXIT_CODE%
if "%BACKEND_AUTO_RESTART%"=="0" exit /b %BACKEND_EXIT_CODE%

echo.
echo [WARN] Backend process stopped unexpectedly. Exit code: %BACKEND_EXIT_CODE%
echo [INFO] Restarting backend in 3 seconds. Press Ctrl+C to stop.
timeout /t 3 /nobreak >nul
goto backend_loop
