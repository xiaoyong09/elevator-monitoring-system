# Frontend Manual API Alignment Checklist

Use this checklist after running the packaged app through the backend entrypoint.

## Preconditions

- Run `deploy\windows\build_frontend.bat`
- Start the app with `deploy\windows\start_backend.bat`
- Open `http://localhost:8000`

## Dashboard

- [ ] Dashboard loads without blank screen
- [ ] Browser console has no `/assets/... 404`
- [ ] Browser console has no `/api/... 404`
- [x] Dashboard shows "联调完成清单（至少留档）" card with three links
- [ ] Elevator cards render when data exists
- [ ] Each elevator card shows a diagnostics-driven health summary, not only online/offline state
- [ ] Triggering a monitor start failure leaves a readable summary on the card and offers a path to detail or config

## Elevator Management

- [ ] `/elevators` loads successfully
- [ ] Creating an elevator returns to a usable list state
- [ ] Opening elevator detail works after page refresh
- [ ] Opening elevator config works after page refresh

## Elevator Detail

- [ ] Snapshot URL is requested from the current host, not hard-coded localhost
- [ ] Start/stop monitor buttons call existing backend endpoints
- [ ] Stats refresh does not crash when no live monitor is active
- [ ] The page shows a persistent health card with current summary, suggested actions, and blocking reason when present
- [ ] When the frame is unavailable, the video area switches to an explanatory placeholder instead of an unexplained broken image
- [ ] Snapshot download failure refreshes diagnostics and leaves the operator with visible next-step guidance

## Elevator Config

- [ ] Snapshot preview loads from the current host
- [ ] Save config updates backend successfully
- [ ] Calibrate request uses existing backend endpoint
- [ ] ROI drawing interaction remains usable in browser
- [ ] When latest frame is unavailable, the page warns before ROI drawing and before calibration
- [ ] Calibration failures remain visible on the page with diagnosis summary and suggested actions

## Alarms

- [ ] `/alarms` loads successfully
- [ ] Alarm list renders when API returns data
- [ ] Start-handle action updates status
- [ ] Resolve action updates status
- [ ] Each alarm can jump directly to the related elevator detail page
- [ ] Start-handle and resolve flows allow the operator to enter handler and note information

## Key Recovery Journeys

- [ ] Startup failure can be observed from Dashboard and continued from elevator detail without losing context
- [ ] Snapshot failure can be diagnosed from elevator detail with persistent page feedback
- [ ] Calibration failure can be diagnosed and retried from elevator config with clear prerequisites
- [ ] Alarm handling can route from the alarm list back to the corresponding elevator diagnosis page

## Settings

- [ ] `/settings` loads successfully
- [ ] Config page reads current backend config
- [ ] Saving config returns success and values persist on refresh
