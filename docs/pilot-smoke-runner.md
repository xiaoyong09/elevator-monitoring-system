# Pilot Smoke Runner

`scripts/pilot_smoke.py` is a semi-automated smoke runner for pilot delivery checks.

It helps verify this chain with one command:

- health check
- create elevator
- read elevator list and detail
- update config and ROI
- optional monitor start
- optional snapshot validation
- synthetic alarm injection
- alarm handle and resolve

## Quick Start

1. Start the backend through [start_backend.bat](/C:/Users/Administrator/Desktop/电梯监控系统/deploy/windows/start_backend.bat)
2. Run the deployment preflight first:

```bat
deploy\windows\run_preflight_check.bat
```

3. If the preflight has no blocking `FAIL`, run:

```bat
python scripts\pilot_smoke.py --cleanup
```

This default run verifies management and alarm handling without requiring a real RTSP camera.

## Live Camera Mode

If a real RTSP camera is available, run:

```bat
python scripts\pilot_smoke.py ^
  --rtsp-url rtsp://admin:password@192.168.1.101:554/Streaming/Channels/101 ^
  --start-monitor ^
  --require-snapshot ^
  --report-json logs\pilot-live-report.json ^
  --cleanup
```

This mode is the recommended baseline for real-camera field checks because it verifies both monitor startup and snapshot availability.

For a fuller field evidence chain, you can add calibration, restart, and evidence export:

```bat
python scripts\pilot_smoke.py ^
  --rtsp-url rtsp://admin:password@192.168.1.101:554/Streaming/Channels/101 ^
  --start-monitor ^
  --require-snapshot ^
  --run-calibrate ^
  --restart-monitor ^
  --evidence-dir logs\pilot-evidence ^
  --report-json logs\pilot-live-report.json ^
  --cleanup
```

## Windows Shortcut

You can also run:

```bat
deploy\windows\run_preflight_check.bat
deploy\windows\run_pilot_smoke.bat --cleanup
```

## Report Output

By default the runner writes a JSON report to:

`logs/pilot-smoke-report.json`

You can override it with:

```bat
python scripts\pilot_smoke.py --report-json logs\pilot-live-report.json
```

For real RTSP联调, recommend using a dedicated report name per site and date, for example:

```bat
python scripts\pilot_smoke.py --report-json logs\pilot-live-site-a-2026-04-04.json
```

## Suggested Field Flow

1. Run `deploy\windows\run_preflight_check.bat` first and save `logs/deployment-preflight.json`.
2. If the preflight has no blocking `FAIL`, run `deploy\windows\run_pilot_smoke.bat --cleanup` to confirm software-side readiness.
3. Create or confirm one real elevator entry with the live RTSP URL.
4. Run live camera mode with `--start-monitor` and `--require-snapshot`.
5. Save the JSON report together with screenshots and the test record template.
6. If the live run fails, inspect `GET /api/elevators/{id}/diagnostics`.
7. If write protection is enabled, add `--operator-token <token>` to the smoke command.
8. Before wallboard or live RTSP testing, disable Windows sleep / auto screen-off.
9. The settings-page voice test only proves local PC speaker playback unless a vendor talkback adapter is delivered.

See the detailed runbook in [rtsp-field-runbook.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/rtsp-field-runbook.md).

## Notes

- Synthetic alarm injection writes directly to the local SQLite database, then verifies the real alarm APIs for handling and resolving.
- `--require-snapshot` must be used together with `--start-monitor`.
- If no real RTSP stream is available, keep monitor and snapshot steps disabled.
- A passing default smoke run does not prove that the real RTSP chain is ready.
- A passing live camera smoke run should still be followed by manual ROI, calibration, and page-side verification.
