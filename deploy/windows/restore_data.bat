@echo off
setlocal

if "%~1"=="" (
  echo 用法: restore_data.bat ^<backup_dir^> [service_name]
  exit /b 1
)

set "BACKUP_DIR=%~1"
set "SERVICE_NAME=ElevatorMonitorSystem"
if not "%~2"=="" (
  set "SERVICE_NAME=%~2"
)

set "ROOT=%~dp0..\.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"

if not exist "%BACKUP_DIR%" (
  echo [ERROR] 备份目录不存在: %BACKUP_DIR%
  exit /b 1
)

sc stop "%SERVICE_NAME%" >nul 2>nul

if exist "%BACKUP_DIR%\data" xcopy "%BACKUP_DIR%\data" "%ROOT%\data\" /E /I /Y >nul
if exist "%BACKUP_DIR%\config" xcopy "%BACKUP_DIR%\config" "%ROOT%\config\" /E /I /Y >nul
if exist "%BACKUP_DIR%\logs" xcopy "%BACKUP_DIR%\logs" "%ROOT%\logs\" /E /I /Y >nul

echo [OK] 恢复完成: %BACKUP_DIR%
echo [INFO] 如需恢复服务，请重新执行 install_service.bat 或手动启动服务。
exit /b 0
