@echo off
setlocal

cd /d "%~dp0\..\.."
python scripts\pilot_smoke.py %*
