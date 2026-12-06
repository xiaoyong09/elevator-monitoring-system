@echo off
setlocal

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

sc stop "%SERVICE_NAME%" >nul 2>nul
"%NSSM%" remove "%SERVICE_NAME%" confirm
if errorlevel 1 exit /b %errorlevel%

echo [OK] 服务已卸载: %SERVICE_NAME%
exit /b 0
