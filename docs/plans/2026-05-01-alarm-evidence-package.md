# Alarm Evidence Package Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Attach detection stats and nearby JPEG evidence frames to alarm records while preserving existing snapshot compatibility.

**Architecture:** Extend `ElevatorMonitor` with a read-only frame-buffer accessor and extend `ElevatorService._attach_alarm_snapshot()` into a compatibility-preserving evidence attachment point. Keep all artifacts under the existing `logs/alarms/...` tree.

**Tech Stack:** Python, OpenCV, NumPy, pytest, existing FastAPI alarm API

---

### Task 1: Persist Detection Stats Snapshot

**Files:**
- Modify: `backend/services/elevator_service.py`
- Modify: `tests/backend/test_alarm_snapshot_api.py`

**Step 1: Write failing test**

Add a fake monitor with `get_latest_stats()` and assert `alarm.extra_data["detection_snapshot"]` contains a deep-copied stats payload.

**Step 2: Run targeted test**

```powershell
pytest tests/backend/test_alarm_snapshot_api.py::test_alarm_records_detection_snapshot_when_monitor_stats_exist -q --basetemp .pytest_tmp_evidence
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Copy latest stats inside `_attach_alarm_snapshot()` before snapshot frame handling.

**Step 4: Run targeted test again**

Expected: PASS.

### Task 2: Save Nearby Evidence Frames

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `tests/backend/test_alarm_snapshot_api.py`

**Step 1: Write failing test**

Add a fake monitor exposing `get_evidence_frames_near()` and assert alarm extra data contains saved frame paths.

**Step 2: Run targeted test**

```powershell
pytest tests/backend/test_alarm_snapshot_api.py::test_alarm_persists_nearby_evidence_frames -q --basetemp .pytest_tmp_evidence
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Add `ElevatorMonitor.get_evidence_frames_near()` and `ElevatorService._save_alarm_evidence_frames()`. Store metadata under `extra_data["evidence_capture"]` and `extra_data["evidence_frames"]`.

**Step 4: Run targeted test again**

Expected: PASS.

### Task 3: Regression Verification

**Step 1: Run alarm tests**

```powershell
pytest tests/backend/test_alarm_snapshot_api.py -q --basetemp .pytest_tmp_evidence
```

Expected: PASS.

**Step 2: Run backend suite**

```powershell
pytest tests/backend -q --basetemp .pytest_tmp_evidence
```

Expected: PASS.

**Step 3: Run frontend build**

```powershell
cd frontend
npm.cmd run build
```

Expected: PASS.
