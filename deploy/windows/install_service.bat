@echo off
setlocal

set "ROOT=%~dp0..\.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "SERVICE_NAME=ElevatorMonitorSystem"

if not "%~1"=="" (
  set "SERVICE_NAME=%~1"
)

if defined NSSM_EXE (
  set "NSSM=%NSSM_EXE%"
) else (
  for /f "delims=" %%I in ('where nssm 2^>nul') do (
    if not defined NSSM set "NSSM=%%I"
  )
)

if not defined NSSM (
  echo [ERROR] 未找到 nssm.exe。请先安装 NSSM，或通过环境变量 NSSM_EXE 指定路径。
  exit /b 1
)

for /f "delims=" %%I in ('where python 2^>nul') do (
  if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
)

if not defined PYTHON_EXE (
  echo [ERROR] 未找到 Python 可执行文件。
  exit /b 1
)

set "LOG_DIR=%ROOT%\logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

"%NSSM%" install "%SERVICE_NAME%" "%PYTHON_EXE%" -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
if errorlevel 1 exit /b %errorlevel%

"%NSSM%" set "%SERVICE_NAME%" AppDirectory "%ROOT%"
"%NSSM%" set "%SERVICE_NAME%" Start SERVICE_AUTO_START
"%NSSM%" set "%SERVICE_NAME%" AppStdout "%LOG_DIR%\service-stdout.log"
"%NSSM%" set "%SERVICE_NAME%" AppStderr "%LOG_DIR%\service-stderr.log"
"%NSSM%" set "%SERVICE_NAME%" AppRotateFiles 1
"%NSSM%" set "%SERVICE_NAME%" AppRotateOnline 1
"%NSSM%" set "%SERVICE_NAME%" AppRotateBytes 10485760

sc start "%SERVICE_NAME%"

echo [OK] 服务已安装并尝试启动: %SERVICE_NAME%
exit /b 0
