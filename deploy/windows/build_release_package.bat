@echo off
setlocal

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_release_package.ps1" %*
exit /b %ERRORLEVEL%
