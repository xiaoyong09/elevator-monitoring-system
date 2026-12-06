@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo   Elevator Monitor - One Click Release
echo ========================================
echo Project: %CD%
echo Start:   %date% %time%
echo.

call deploy\windows\build_release_package.bat %* 2>&1
set EXITCODE=%ERRORLEVEL%

echo.
echo ========================================
if "%EXITCODE%"=="0" (
    echo [OK] Release package completed. Artifacts are in dist\
) else (
    echo [FAIL] Release package failed with exit code %EXITCODE%
    echo Scroll up to see the full output and identify the cause.
)
echo End: %date% %time%
echo ========================================
echo.
echo Press any key to close...
pause >nul

endlocal & exit /b %EXITCODE%
