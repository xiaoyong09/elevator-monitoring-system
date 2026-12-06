@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing Python environment. See docs/pure-video-upgrade.md
  pause
  exit /b 1
)
set "ELEVATOR_MONITOR_CONFIG_PATH=%CD%\config\video-only.json"
".venv\Scripts\python.exe" scripts\video_model_check.py
if errorlevel 1 (
  echo Model check failed. See logs/video-only/model-check.json
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
