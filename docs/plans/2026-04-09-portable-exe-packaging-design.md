# Portable EXE Packaging Design

**Topic:** Windows portable EXE packaging for the elevator monitoring system

**Date:** 2026-04-09

## Background

The current project is a single-machine application built from:

- a FastAPI backend
- a prebuilt Vue frontend served by the backend
- local SQLite storage
- local configuration, logs, and optional audio features

At the moment, the recommended startup flow depends on:

- a working Python installation
- a prebuilt frontend in `frontend/dist`
- Windows batch files for environment checks and startup

That is acceptable for development and pilot engineering, but not ideal for distribution to operators or customer-side trial machines.

## Goal

Produce a **portable Windows green package** that:

- does not require Python or Node.js to be installed on the target machine
- starts from a single user-facing EXE inside a distribution folder
- automatically serves the packaged frontend and backend together
- remains usable across common Windows 10/11 x64 office environments

## Recommended Direction

Use a **PyInstaller one-folder portable package** with a dedicated launcher entrypoint.

This is the best fit for the current architecture because:

- the backend is already a stable Python application
- the frontend is already buildable into static assets
- the current product model is browser-based, not a native desktop UI
- one-folder mode is more reliable than one-file mode for OpenCV-heavy projects

## Why Not Single-File EXE

Single-file packaging looks simpler to users, but for this project it creates more risk:

- larger startup overhead due to extraction
- higher antivirus false-positive risk
- harder debugging when native dependencies fail
- more brittle handling of frontend assets, OpenCV binaries, and optional voice libraries

The user-facing experience can still be simple with a portable folder:

- unzip
- double-click `ElevatorMonitor.exe`
- browser opens automatically

## Target Output Shape

The distribution should look like this:

```text
dist/
  ElevatorMonitor/
    ElevatorMonitor.exe
    _internal/...
    README-使用说明.txt
    config/
    docs/
```

The exact runtime support directory name can be whatever PyInstaller emits, but the user-facing contract is:

- one portable folder
- one obvious EXE entrypoint
- no manual backend or frontend build step on the target machine

## Runtime Startup Flow

The packaged application should follow this startup sequence:

1. Resolve a writable runtime root.
2. Prepare `config`, `data`, and `logs`.
3. Copy default config if no user config exists yet.
4. Choose a usable localhost port.
5. Start the FastAPI app through Uvicorn in-process.
6. Wait for `/health` to become available.
7. Open the default browser to the local homepage.
8. If browser opening fails, print the local URL and log path clearly.

## Writable Directory Strategy

To support different machine policies, the launcher should use a two-level fallback:

### Preferred

Use a runtime directory next to the EXE when that directory is writable.

This preserves the expected “portable folder” behavior when the package is placed on:

- desktop
- a normal project folder
- a writable shared folder
- a removable drive

### Fallback

When the EXE directory is not writable, fall back to:

`%LOCALAPPDATA%\ElevatorMonitor`

This protects the package when users place it under locations such as:

- `Program Files`
- tightly restricted corporate folders
- read-only deployment shares

The app should persist:

- config
- database
- logs

in the writable runtime root, not inside PyInstaller temp extraction locations.

## Port Strategy

The launcher should not assume port `8000` is always free.

Recommended behavior:

- start from configured or default port
- if occupied, try the next available localhost port within a small range
- show the final URL in logs and console output

This avoids startup failure on machines that already have another local service using the default port.

## Browser Strategy

Do not bundle Chromium or migrate the app to Electron for this task.

Instead:

- use the system default browser
- open the local URL after health check passes
- degrade gracefully when automatic opening fails

This keeps the package smaller and more compatible with ordinary office environments.

## Dependency Strategy

### Included in the package

- Python runtime
- backend source and imported dependencies
- frontend built assets from `frontend/dist`
- default config template
- optional support docs and user instructions

### Not required on target machine

- Python
- Node.js
- npm

### Optional or non-blocking features

Voice support should not block the main application from launching.

If a voice dependency or target environment capability is unavailable:

- monitoring, configuration, alarms, and diagnostics should still work
- the failure should be logged, not cause total startup failure

## Packaging Components

The implementation should add:

- a dedicated launcher script, separate from `backend/main.py`
- a PyInstaller spec file
- a Windows build batch script for the portable package
- a lightweight smoke verification step for the packaged result
- distribution documentation for operators

## Verification Criteria

Portable packaging is only considered successful when all of these are true:

- the build produces a portable folder with `ElevatorMonitor.exe`
- the packaged EXE starts on a machine without Python or Node.js
- `/health` responds after startup
- the homepage loads
- config/data/logs are created in a writable location
- port fallback works or is clearly logged
- failures do not silently exit

## Known Limits

This design targets:

- Windows 10/11
- x64
- common office PCs

It does not attempt to fully support:

- Windows 7
- 32-bit systems
- fully locked-down hosts with browser launch restrictions and no writable user space
- full native desktop shell behavior

## Delivery Positioning

Even after packaging, the product remains a:

**portable auxiliary warning and field-debugging system**

Packaging does not upgrade it into:

- a fully native desktop client
- a formally certified emergency system
- a substitute for manual emergency workflows

## Repository Note

This workspace is not currently a Git repository, so the design can be saved locally but not committed from this directory.
