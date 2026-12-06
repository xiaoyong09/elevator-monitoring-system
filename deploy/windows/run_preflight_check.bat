@echo off
setlocal

cd /d "%~dp0\..\.."

python scripts\deployment_preflight.py %*
