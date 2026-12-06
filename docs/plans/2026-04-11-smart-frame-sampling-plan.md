# 智能抽帧调度 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add dynamic frame sampling based on elevator state and motion intensity to reduce CPU load at scale.

**Architecture:** Implement a light-weight scheduler inside `ElevatorMonitor._process_loop` to decide whether to process a frame based on target FPS derived from state + motion magnitude.

**Tech Stack:** Python, OpenCV, existing ElevatorMonitor pipeline.

---

### Task 1: Add dynamic sampling logic

**Files:**
- Modify: `C:\Users\Administrator\Desktop\电梯监控系统\backend\core\elevator_monitor.py`
- Test: `C:\Users\Administrator\Desktop\电梯监控系统\tests\backend\test_monitor_sampling.py` (new)

**Step 1: Write the failing test**

```python
from backend.core.elevator_monitor import ElevatorMonitor, ElevatorConfig


def test_target_fps_by_state_and_motion():
    monitor = ElevatorMonitor(ElevatorConfig())
    assert monitor._get_target_fps("RUNNING", 0.1) == 5
    assert monitor._get_target_fps("IDLE", 0.1) == 1
    assert monitor._get_target_fps("IDLE", 0.5) == 3
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_sampling.py::test_target_fps_by_state_and_motion -v`  
Expected: FAIL (method not found).

**Step 3: Write minimal implementation**

Implement in `ElevatorMonitor`:
- Add `_last_process_at` field.
- Add `_get_target_fps(state, motion_mag)` implementing default strategy.
- Add `_should_process(now, target_fps)` returning True if enough time elapsed.
- In `_process_loop`, after reading a frame, calculate `target_fps` and skip `_process_frame` when `_should_process` is false.
- Use last known motion magnitude from `_latest_stats` (fallback to 0.0).
- Use `state_machine.get_status()` for state string.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_sampling.py::test_target_fps_by_state_and_motion -v`  
Expected: PASS.

**Step 5: Commit**

```bash
git add backend/core/elevator_monitor.py tests/backend/test_monitor_sampling.py
git commit -m "feat: add smart frame sampling scheduler"
```

