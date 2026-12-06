# Formal Delivery Gap Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Move the elevator monitoring project from a pilot-deployable software baseline to a formally deliverable field system with acceptance evidence, operational safety, and deployment support.

**Architecture:** Keep the current single-machine FastAPI + Vue + SQLite + OpenCV architecture as the delivery baseline. Close the remaining gap in three layers: field validation, product hardening, and deployment/operations. Prioritize work that produces acceptance evidence before adding new features.

**Tech Stack:** Python 3.12, FastAPI, SQLite, OpenCV, Vue 3, Vite, Pinia, Element Plus, Windows batch

---

## Verified Baseline (2026-04-04)

- `pytest -q` passed with `14 passed`
- `deploy\windows\build_frontend.bat` completed successfully
- Backend startup and `python scripts/pilot_smoke.py --base-url http://127.0.0.1:8000 --cleanup` passed
- Software-side CRUD, config persistence, SPA asset delivery, and synthetic alarm lifecycle are verified
- Real RTSP access, snapshot success, live calibration, voice playback on target hardware, multi-device stability, security, and serviceized deployment are not yet verified

## Delivery Definition

**Pilot-ready:** Single-machine deployment works, pages load, CRUD works, synthetic alarm loop works, and at least one RTSP camera can be connected for on-site trial.

**Formally deliverable:** In addition to pilot readiness, the project has on-site evidence for real camera workflows, agreed alarm-effectiveness validation, minimal security and audit controls, serviceized deployment and rollback instructions, and signed acceptance records.

---

## P0: Must Finish Before Formal Delivery

### Task 1: Close the real RTSP field loop

**Why this matters:** The current codebase is software-ready but still lacks proof that the real camera chain works end to end.

**Likely files and artifacts:**
- Modify: `backend/api/elevators.py`
- Modify: `backend/core/elevator_monitor.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/ElevatorConfig.vue`
- Update: `测试记录表.md`
- Update: `部署测试指南.md`

**Checklist:**
1. Connect at least one real RTSP camera in the target network.
2. Verify `POST /api/elevators/{id}/start` succeeds against the real source.
3. Verify `GET /api/elevators/{id}/snapshot` returns a valid image after startup.
4. Verify `POST /api/elevators/{id}/calibrate` completes on live frames.
5. Verify ROI save, refresh, and restart behavior on the same elevator.
6. Record camera model, stream URL pattern, network prerequisites, and failure modes.

**Acceptance evidence:**
- One signed test record showing RTSP connect, start, snapshot, calibrate, and restart all passed
- A saved smoke report or equivalent manual record from the trial machine
- At least one known-failure case documented with diagnostics and operator guidance

**Effort:** 3-5 working days with site access

**Dependencies:** Real camera, field network access, operator support

### Task 2: Produce an alarm-effectiveness validation baseline

**Why this matters:** Formal delivery cannot rely on "API works"; it needs evidence that trap and door-block detection are usable in the field.

**Likely files and artifacts:**
- Modify: `backend/core/state_machine.py`
- Modify: `backend/core/door_detector.py`
- Modify: `backend/core/motion_detector.py`
- Modify: `backend/core/roi_manager.py`
- Modify: `config/system.json`
- Create: `docs/alarm-validation-report.md`

**Checklist:**
1. Collect representative sample videos or controlled field clips for normal operation, idle cabin, blocked door, and trapped-person simulation.
2. Define the acceptance rubric with the delivery stakeholders before tuning thresholds.
3. Run controlled validation for trap alarms and door-block alarms.
4. Record false positives, false negatives, and threshold settings per scene.
5. Freeze a recommended default parameter set for the pilot site.
6. Capture scenes where the current algorithm is unreliable and define operator-side mitigation.

**Acceptance evidence:**
- A versioned validation report with sample list, thresholds, outcomes, and conclusion
- Customer-facing statement of current algorithm boundary and known exceptions
- Approved default parameter profile for at least one target site

**Effort:** 4-7 working days depending on sample availability

**Dependencies:** Real or replayable field footage, stakeholder sign-off on acceptance rubric

### Task 3: Add minimum security, authentication, and audit controls

**Why this matters:** The current application is open by default and does not meet normal formal-delivery expectations.

**Likely files and artifacts:**
- Modify: `backend/main.py`
- Modify: `backend/api/*.py`
- Create: `backend/services/auth_service.py`
- Create: `backend/models/user.py`
- Create: `frontend/src/views/Login.vue`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/utils/api.js`
- Create: `docs/security-baseline.md`

**Checklist:**
1. Decide the minimum access model for formal delivery: shared operator account or named accounts.
2. Protect write operations and sensitive reads behind authentication.
3. Add audit logging for login, config changes, monitor start/stop, and alarm handling.
4. Restrict CORS and deployment defaults to the real environment.
5. Document credential initialization and rotation process.

**Acceptance evidence:**
- Unauthenticated requests to protected endpoints are rejected
- Audit log contains who changed configuration and who handled alarms
- Delivery document includes credential setup and recovery steps

**Effort:** 3-5 working days for a minimal but real baseline

**Dependencies:** Customer policy on account model and password handling

### Task 4: Serviceize deployment and operations on Windows

**Why this matters:** Batch startup is enough for trial work, but not enough for formal handoff.

**Likely files and artifacts:**
- Modify: `deploy/windows/start_backend.bat`
- Create: `deploy/windows/install_service.bat`
- Create: `deploy/windows/uninstall_service.bat`
- Create: `deploy/windows/backup_data.bat`
- Create: `deploy/windows/restore_data.bat`
- Create: `docs/windows-service-deployment.md`

**Checklist:**
1. Choose the Windows service approach and make install/uninstall reproducible.
2. Add automatic restart behavior and startup dependency notes.
3. Define log directory, retention, and manual collection flow.
4. Add SQLite backup and restore scripts.
5. Test cold boot, service restart, and rollback to a previous build.

**Acceptance evidence:**
- Fresh-machine installation guide works end to end
- Service survives reboot and can be stopped/started by operators
- Backup and restore drill is documented and tested once

**Effort:** 2-4 working days

**Dependencies:** Target OS version, installer permissions, operator account permissions

### Task 5: Prepare the formal delivery evidence pack

**Why this matters:** Even if the system works, formal delivery fails without signed artifacts, manuals, and rollback guidance.

**Likely files and artifacts:**
- Update: `测试记录表.md`
- Update: `快速启动指南.md`
- Update: `部署测试指南.md`
- Create: `docs/operator-runbook.md`
- Create: `docs/rollback-plan.md`
- Create: `docs/as-built-config.md`

**Checklist:**
1. Turn the existing checklist templates into a site-specific acceptance pack.
2. Capture the exact deployed versions, config values, and hardware assumptions.
3. Write the operator runbook for daily use and common failures.
4. Write the rollback steps for frontend build, backend package, and config/database restore.
5. Complete and sign the on-site test record.

**Acceptance evidence:**
- Signed acceptance checklist
- Operator runbook handed over
- Rollback instructions verified at least once in rehearsal

**Effort:** 1-2 working days after the technical items are complete

**Dependencies:** Completed field test results, named project owner and site owner

---

## P1: Important Hardening After P0 or In Parallel

### Task 6: Run multi-device and long-duration stability testing

**Focus:** Verify 1/2/4+ camera scenarios, long-run memory and CPU behavior, RTSP reconnection, and overnight operation.

**Likely files and artifacts:**
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/core/elevator_monitor.py`
- Create: `tests/backend/test_long_run_baseline.md`
- Create: `docs/stability-test-report.md`

**Acceptance evidence:**
- A long-run report with CPU, memory, disconnect/reconnect observations, and issue list

**Effort:** 3-5 working days including soak time

### Task 7: Complete voice and message-push operability

**Focus:** The project has voice configuration fields, but formal delivery needs a complete operator-visible test loop.

**Likely files and artifacts:**
- Modify: `backend/services/voice_service.py`
- Modify: `backend/api/config.py`
- Modify: `frontend/src/views/Settings.vue`
- Create: `backend/api/notifications.py`

**Acceptance evidence:**
- Operators can trigger a test voice playback from UI or documented command
- If push is in scope, a test push can be generated and recorded

**Effort:** 1-3 working days depending on push scope

### Task 8: Add observability and maintenance basics

**Focus:** Health is present, but formal delivery benefits from log rotation, operational counters, and simple maintenance visibility.

**Likely files and artifacts:**
- Modify: `backend/main.py`
- Modify: `backend/services/database.py`
- Create: `backend/services/logging_service.py`
- Create: `docs/maintenance-checklist.md`

**Acceptance evidence:**
- Logs are searchable and rotated
- Operators know where to inspect health, alarms, and recent failures

**Effort:** 2-3 working days

---

## P2: Optimization and Next-Stage Upgrades

### Task 9: Improve operator UX and error recovery

**Focus:** Better diagnostics visibility, retry guidance, and clearer failure messaging in the frontend.

**Likely files and artifacts:**
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/ElevatorConfig.vue`
- Modify: `frontend/src/views/AlarmList.vue`

**Effort:** 1-2 working days

### Task 10: Reduce frontend bundle size and startup weight

**Focus:** The production build currently reports a large JS chunk. This is not a formal-delivery blocker, but it should be cleaned up if the deployment environment is weak.

**Likely files and artifacts:**
- Modify: `frontend/vite.config.js`
- Modify: `frontend/src/main.js`
- Review: `frontend/src/views/*.vue`

**Acceptance evidence:**
- Bundle warning reduced or documented as acceptable for target hardware

**Effort:** 1-2 working days

### Task 11: Plan the next algorithm upgrade path

**Focus:** The current people detection and calibration logic are minimal implementations. Future delivery stages may require stronger models or more robust heuristics.

**Likely files and artifacts:**
- Modify: `backend/core/elevator_monitor.py`
- Create: `docs/algorithm-upgrade-options.md`

**Effort:** 2-4 working days for analysis and prototype planning

---

## Recommended Execution Order

1. Finish **Task 1** and prove one real camera can run end to end.
2. Run **Task 2** so the delivery team knows whether the current algorithm is acceptable or needs mitigation.
3. Complete **Task 4** and **Task 5** so deployment, rollback, and handoff become real.
4. Add **Task 3** before formal sign-off if the customer expects any normal security baseline.
5. Use **P1** tasks to harden the system once the site can already operate it.

## Rough Schedule

- **Week 1:** Task 1 + Task 2 kickoff
- **Week 2:** Finish Task 2 + Task 4
- **Week 3:** Task 3 + Task 5 + acceptance rehearsal
- **Week 4+:** P1 hardening based on pilot findings

## Delivery Gate Summary

**Can enter pilot:** Yes, once at least one real RTSP camera is stable and the existing pilot checklist is completed.

**Can enter formal delivery:** No, not until P0 tasks are closed with evidence.

## Notes for the Team

- Do not treat synthetic alarm success as proof of field readiness.
- Do not treat frontend page availability as proof of camera readiness.
- Do not promise accuracy without a recorded validation set and signed conclusion.
- Prefer evidence-producing work over feature expansion until formal delivery gates are cleared.
