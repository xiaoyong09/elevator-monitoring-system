@echo off
setlocal

set "ROOT=%~dp0..\.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%I"
set "BACKUP_DIR=%ROOT%\backups\backup-%STAMP%"

mkdir "%BACKUP_DIR%" >nul 2>nul

if exist "%ROOT%\data" xcopy "%ROOT%\data" "%BACKUP_DIR%\data\" /E /I /Y >nul
if exist "%ROOT%\config" xcopy "%ROOT%\config" "%BACKUP_DIR%\config\" /E /I /Y >nul
if exist "%ROOT%\logs" xcopy "%ROOT%\logs" "%BACKUP_DIR%\logs\" /E /I /Y >nul

echo [OK] 备份完成: %BACKUP_DIR%
exit /b 0
