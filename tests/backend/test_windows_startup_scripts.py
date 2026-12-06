from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _read_script(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_release_entry_script_has_no_utf8_bom_and_reports_its_actual_exit_code():
    script_path = ROOT / "一键打包发布.bat"
    raw = script_path.read_bytes()
    script = raw.decode("utf-8")

    assert not raw.startswith(b"\xef\xbb\xbf")
    assert script.startswith("@echo off")
    assert "exit code %EXITCODE%" in script
    assert "%EXITLEVEL%" not in script


def test_root_startup_script_reuses_healthy_backend_before_calling_backend_launcher():
    script = _read_script("启动系统.bat")

    health_check = script.index("Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%'")
    open_existing = script.index("Backend already healthy")
    backend_call = script.index("call deploy\\windows\\start_backend.bat")

    assert health_check < backend_call
    assert open_existing < backend_call
    assert "Start-Process '%APP_URL%'" in script
    assert "BACKEND_WATCH_EXISTING=1" in script
    assert "BACKEND_OPEN_EXISTING=0" in script
    assert "BACKEND_ALREADY_HEALTHY=1" in script
    assert 'if not "%BACKEND_ALREADY_HEALTHY%"=="1" start "" /min powershell' in script


def test_backend_start_script_reuses_healthy_backend_before_binding_port():
    script = _read_script("deploy/windows/start_backend.bat")

    health_check = script.index("Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%'")
    open_existing = script.index("Backend already healthy")
    watch_existing = script.index("goto watch_existing_backend", open_existing)
    uvicorn_start = script.index('"%PYTHON_EXE%" -m uvicorn')

    assert health_check < uvicorn_start
    assert open_existing < uvicorn_start
    assert watch_existing < uvicorn_start
    assert "Start-Process '%APP_URL%'" in script
    assert ":watch_existing_backend" in script
    assert "Existing backend health check failed" in script


def test_backend_start_script_prepares_environment_before_taking_over_existing_backend():
    script = _read_script("deploy/windows/start_backend.bat")

    health_failed = script.index("Existing backend health check failed")
    prepare_jump = script.index("goto prepare_backend", health_failed)
    prepare_label = script.index(":prepare_backend")
    check_env = script.index("call deploy\\windows\\check_env.bat", prepare_label)
    loop_label = script.index(":backend_loop")

    assert health_failed < prepare_jump
    assert prepare_label < check_env < loop_label


def test_startup_scripts_pick_a_free_port_when_requested_port_is_unhealthy():
    root_script = _read_script("启动系统.bat")
    backend_script = _read_script("deploy/windows/start_backend.bat")

    for script in (root_script, backend_script):
        initial_health = script.index("Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%'")
        port_picker = script.index("TcpListener")
        recompute_url = script.index("Requested port %REQUESTED_PORT% is unavailable", port_picker)

        assert initial_health < port_picker < recompute_url
        assert 'set "REQUESTED_PORT=%PORT%"' in script
        assert 'set "APP_URL=http://%BROWSER_HOST%:%PORT%"' in script


def test_backend_start_script_restarts_uvicorn_after_unexpected_exit():
    script = _read_script("deploy/windows/start_backend.bat")

    loop_label = script.index(":backend_loop")
    uvicorn_start = script.index('"%PYTHON_EXE%" -m uvicorn')
    restart_message = script.index("Backend process stopped unexpectedly")
    goto_loop = script.index("goto backend_loop", restart_message)

    assert loop_label < uvicorn_start
    assert uvicorn_start < restart_message
    assert restart_message < goto_loop
    assert "BACKEND_AUTO_RESTART" in script


def test_backend_start_script_only_restarts_when_explicitly_requested():
    script = _read_script("deploy/windows/start_backend.bat")

    assert 'if "%BACKEND_AUTO_RESTART%"=="" set BACKEND_AUTO_RESTART=0' in script
    assert 'if "%BACKEND_AUTO_RESTART%"=="0" exit /b %BACKEND_EXIT_CODE%' in script


def test_backend_start_script_does_not_restart_after_ctrl_c_even_in_supervisor_mode():
    script = _read_script("deploy/windows/start_backend.bat")

    ctrl_c_exit = script.index('if "%BACKEND_EXIT_CODE%"=="-1073741510" exit /b %BACKEND_EXIT_CODE%')
    restart_check = script.index('if "%BACKEND_AUTO_RESTART%"=="0" exit /b %BACKEND_EXIT_CODE%')

    assert ctrl_c_exit < restart_check


def test_backend_start_script_defaults_to_write_protection():
    script = _read_script("deploy/windows/start_backend.bat")

    assert 'set ELEVATOR_MONITOR_ALLOW_OPEN_WRITE=1' not in script
    assert 'set "ELEVATOR_MONITOR_ALLOW_OPEN_WRITE=1"' not in script
    assert 'if "%ELEVATOR_MONITOR_ALLOW_OPEN_WRITE%"=="1"' in script
    assert "explicit ELEVATOR_MONITOR_ALLOW_OPEN_WRITE=1" in script


def test_portable_installer_script_enforces_field_write_protection_defaults():
    script = _read_script("deploy/windows/install_portable_package.bat")

    assert "Failed to enforce field write protection defaults" in script
    assert "Set-JsonValue $payload 'auth_enabled' $true" in script
    assert "Set-JsonValue $payload 'operator_token'" in script
    assert "RandomNumberGenerator]::Create()" in script


def test_release_build_runs_backend_and_frontend_tests_with_selected_python():
    script = _read_script("deploy/windows/build_release_package.ps1")

    assert 'Invoke-Checked "Backend tests"' in script
    assert "& $python -m pytest" in script
    assert 'Invoke-Checked "Frontend tests"' in script
    assert "$env:PYTHON_EXE = $python" in script


def test_release_build_rejects_broken_virtual_environment_python():
    script = _read_script("deploy/windows/build_release_package.ps1")

    assert 'import sys; print(sys.executable)' in script
    assert "No working Python interpreter was found" in script


def test_portable_and_installer_builds_reuse_selected_python():
    portable_script = _read_script("deploy/windows/build_portable_exe.bat")
    installer_script = _read_script("deploy/windows/build_installer_exe.ps1")

    assert '"%PYTHON_EXE%" -m PyInstaller' in portable_script
    assert "$env:PYTHON_EXE" in installer_script
    assert "& $python -m PyInstaller" in installer_script
