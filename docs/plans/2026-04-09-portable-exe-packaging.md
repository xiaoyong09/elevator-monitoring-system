# Portable EXE Packaging Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Package the elevator monitoring system into a Windows portable EXE folder that starts the local backend, serves the built frontend, and works on typical Windows 10/11 x64 machines without requiring Python or Node.js.

**Architecture:** Add a dedicated launcher entrypoint for packaged startup rather than using `backend/main.py` directly as the user-facing EXE. Use PyInstaller one-folder packaging so Python, backend dependencies, and built frontend assets travel together reliably, while runtime data is redirected into a writable directory beside the EXE or under `%LOCALAPPDATA%`.

**Tech Stack:** Python 3.12, FastAPI, Uvicorn, PyInstaller, Windows batch, Vue built assets

---

### Task 1: Add failing tests for runtime path and startup configuration helpers

**Files:**
- Create: `tests/backend/test_portable_launcher.py`
- Create: `scripts/launcher.py`

**Step 1: Write the failing test**

```python
from pathlib import Path

from scripts.launcher import choose_runtime_root


def test_choose_runtime_root_falls_back_to_localappdata_when_app_dir_not_writable(tmp_path, monkeypatch):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    runtime_root = choose_runtime_root(app_dir, app_dir_writable=False)

    assert runtime_root == Path(tmp_path / "local" / "ElevatorMonitor")
```

Add at least one more test for the writable-directory case.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_portable_launcher.py -q`
Expected: FAIL because `scripts.launcher` does not exist yet.

**Step 3: Write minimal implementation**

Implement helper functions in `scripts/launcher.py` for:

- resolving the packaged app root
- choosing writable runtime root
- resolving runtime `config`, `data`, and `logs` directories

Do not start the server yet. Keep this task focused on path logic.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_portable_launcher.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because this workspace is not a Git repository.

### Task 2: Add launcher startup flow with health check and browser-opening helpers

**Files:**
- Modify: `scripts/launcher.py`
- Modify: `tests/backend/test_portable_launcher.py`

**Step 1: Write the failing test**

Add tests for:

- port selection falls back when the preferred port is occupied
- health wait loop recognizes a successful `/health`
- browser open failure does not raise an unhandled exception

Example shape:

```python
def test_pick_port_moves_to_next_available_when_default_is_taken():
    port = pick_available_port(8000, is_port_open=lambda p: p != 8000)
    assert port == 8001
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_portable_launcher.py -q`
Expected: FAIL because the helpers do not exist yet.

**Step 3: Write minimal implementation**

Extend the launcher with helpers to:

- pick a localhost port from a preferred start value
- wait for health readiness
- open the default browser safely

Keep business startup separate from these helpers.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_portable_launcher.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 3: Redirect runtime config/data/logs for packaged execution

**Files:**
- Modify: `backend/main.py`
- Modify: `backend/models/config.py`
- Modify: `tests/backend/test_delivery_smoke_flow.py`
- Modify: `tests/backend/test_portable_launcher.py`

**Step 1: Write the failing test**

Write a test proving runtime paths can be overridden without editing repo files in place.

Example:

```python
def test_system_config_load_uses_runtime_override_path(tmp_path):
    ...
```

If a cleaner test shape emerges during inspection, use that instead.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_portable_launcher.py -q`
Expected: FAIL until runtime override support exists.

**Step 3: Write minimal implementation**

Add an override mechanism so packaged startup can direct:

- config path
- db path
- log path

into the chosen runtime root.

Prefer environment variables or a lightweight startup context rather than invasive refactors.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_portable_launcher.py -q`
Expected: PASS

Then run: `pytest tests/backend/test_delivery_smoke_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 4: Build the packaged launcher entrypoint

**Files:**
- Modify: `scripts/launcher.py`
- Create: `README-使用说明.txt`

**Step 1: Write the failing check**

Define the required startup behavior:

- prepares runtime directories
- copies default config on first run
- starts the Uvicorn-hosted app
- prints the effective URL
- opens the browser after health succeeds

Treat any missing behavior as the failing condition.

**Step 2: Run check to verify it fails**

Run: `python scripts/launcher.py --help`
Expected: Either missing file/CLI or missing behavior support.

**Step 3: Write minimal implementation**

Add the actual launcher main routine with:

- runtime path setup
- optional `--no-browser`
- optional `--port`
- backend startup
- health wait
- browser open

Add a concise user instruction file for the packaged folder.

**Step 4: Run test to verify it passes**

Run: `python scripts/launcher.py --help`
Expected: exit code 0 and clear CLI help.

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 5: Add PyInstaller spec and Windows build script

**Files:**
- Create: `packaging/portable_exe.spec`
- Create: `deploy/windows/build_portable_exe.bat`
- Modify: `tests/backend/test_acceptance_docs.py`

**Step 1: Write the failing test**

Add existence checks for:

- `packaging/portable_exe.spec`
- `deploy/windows/build_portable_exe.bat`

If a similar packaging test already exists, extend it.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_acceptance_docs.py -q`
Expected: FAIL until the files exist.

**Step 3: Write minimal implementation**

Create:

- a PyInstaller spec that packages `scripts/launcher.py`
- frontend built assets
- default config/docs assets
- any required hidden imports or data declarations

Create a Windows batch file that:

- checks for PyInstaller
- builds the frontend if needed
- runs the spec
- stages `dist/ElevatorMonitor/`

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_acceptance_docs.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 6: Update smoke and packaging verification docs

**Files:**
- Modify: `docs/system-positioning.md`
- Create: `docs/portable-exe-usage.md`
- Modify: `deploy/windows/README.md`
- Modify: `docs/pilot-smoke-runner.md`

**Step 1: Write the failing check**

List the required documentation outcomes:

- how to build the portable package
- how to run it
- what directories are writable
- how auth tokens interact with the portable package
- reminder that packaging does not change the product’s “auxiliary warning” positioning

Treat missing coverage as the failing condition.

**Step 2: Run check to verify it fails**

Review the docs manually.
Expected: Coverage for packaged EXE usage is incomplete.

**Step 3: Write minimal implementation**

Add a dedicated portable usage doc and update deployment docs to reference it.

**Step 4: Run check to verify it passes**

Review the updated docs and confirm all required topics are covered.

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 7: Add a packaging verification command path

**Files:**
- Modify: `tests/backend/test_pilot_smoke_runner.py`
- Optionally modify: `deploy/windows/build_portable_exe.bat`

**Step 1: Write the failing test**

Add a help-surface or command-surface assertion for the packaging build flow if useful.

Keep it narrow. For example:

- build script exists
- launcher help is available
- docs mention the portable build command

**Step 2: Run test to verify it fails**

Run the targeted pytest command.
Expected: FAIL until the referenced surface exists.

**Step 3: Write minimal implementation**

Add the missing command surface or doc reference.

**Step 4: Run test to verify it passes**

Run the targeted pytest command again.
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 8: Run full verification and document blockers

**Files:**
- Review: `tests/backend/*.py`
- Review: `frontend/tests/*.js`
- Review: packaging outputs if build succeeds

**Step 1: Run backend verification**

Run: `pytest -q`
Expected: PASS

**Step 2: Run frontend verification**

Run: `npm test`
Expected: PASS

**Step 3: Run frontend production build**

Run: `npm run build`
Expected: PASS

**Step 4: Run portable packaging build**

Run: `deploy\windows\build_portable_exe.bat`
Expected: Successful portable output, or a clearly documented blocker such as missing PyInstaller in the environment.

**Step 5: Record actual outcome**

If packaging cannot be completed in the current environment, document exactly what is missing rather than claiming success.
