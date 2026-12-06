@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_installer_exe.ps1"
exit /b %ERRORLEVEL%
