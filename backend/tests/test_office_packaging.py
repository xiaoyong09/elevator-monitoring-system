"""Office deployment checks that differ from a developer workstation."""
from pathlib import Path
from backend.services.voice_service import _windows_powershell
from scripts.video_pilot_release import RELEASE, RUNTIME_NAME
from scripts import video_pilot_launcher, video_pilot_installer


def test_windows_speech_resolves_system_executable_without_path(tmp_path, monkeypatch):
    executable=tmp_path/'System32/WindowsPowerShell/v1.0/powershell.exe'
    executable.parent.mkdir(parents=True); executable.write_bytes(b'test')
    monkeypatch.setenv('SystemRoot',str(tmp_path));monkeypatch.setenv('PATH','')
    assert Path(_windows_powershell())==executable


def test_office_installation_is_separate_from_previous_field_runtime():
    assert RUNTIME_NAME=='ElevatorMonitorOfficeTest'
    assert video_pilot_launcher.APP_NAME==video_pilot_installer.APP_NAME==RUNTIME_NAME
    assert video_pilot_installer.EXE_NAME=='ElevatorMonitorVideoPilot.exe'
    assert RELEASE!='2026.12.03-video-pilot.1'
