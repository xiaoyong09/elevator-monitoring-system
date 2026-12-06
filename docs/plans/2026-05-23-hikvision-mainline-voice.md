# Hikvision Mainline Voice Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Close the Hikvision-first voice path so door-block warning stays working and trapped-passenger `tip` reassurance actually reaches the shared voice delivery pipeline.

**Architecture:** Extend `ElevatorService` to surface monitor notification events, then let `backend.main` consume those events and route `tip` notifications through `VoiceService.speak_tip(...)` with elevator context. Keep existing alarm voice delivery intact and add tests before each change.

**Tech Stack:** Python 3, FastAPI lifespan/runtime context, backend service callbacks, pytest

---

### Task 1: Lock the missing `tip` delivery contract with tests

**Files:**
- Modify: `tests/backend/test_voice_service_talkback.py`
- Modify: `tests/backend/test_app_runtime_context.py`

**Step 1: Write the failing test**

Add one test that proves `VoiceService.speak_tip(elevator=...)` uses the Hikvision-compatible camera adapter and the `trap_tip` preset.

Add one lifespan/runtime test that:

- starts `backend.main.app`
- captures the callback registered for `on_notification`
- triggers that callback with `notification_type="tip"`
- verifies `voice_service.speak_tip(...)` was called for the matching elevator

**Step 2: Run test to verify it fails**

Run:

```bash
pytest tests/backend/test_voice_service_talkback.py tests/backend/test_app_runtime_context.py -k "tip or notification" -v
```

Expected:

- the new `speak_tip` delivery test may pass or fail depending on current coverage
- the runtime notification-dispatch test must fail because `ElevatorService` does not yet expose `on_notification`

**Step 3: Write minimal implementation**

Implement only what the tests require:

- add `on_notification` to `ElevatorService._callbacks`
- register monitor `on_notification`
- add `_handle_notification(...)` and emit `elevator_id` + `notification_type`
- register an app-level notification callback in `backend/main.py`
- route `notification_type == "tip"` to `voice_service.speak_tip(elevator=target_elevator)`

**Step 4: Run test to verify it passes**

Run:

```bash
pytest tests/backend/test_voice_service_talkback.py tests/backend/test_app_runtime_context.py -k "tip or notification" -v
```

Expected: PASS

**Step 5: Commit**

```bash
git add tests/backend/test_voice_service_talkback.py tests/backend/test_app_runtime_context.py backend/services/elevator_service.py backend/main.py
git commit -m "feat: wire trap tip voice through runtime callbacks"
```

### Task 2: Regress the existing Hikvision alarm path

**Files:**
- Reuse: `tests/backend/test_voice_service_talkback.py`
- Reuse: `tests/backend/test_app_runtime_context.py`

**Step 1: Run focused regression**

Run:

```bash
pytest tests/backend/test_voice_service_talkback.py tests/backend/test_app_runtime_context.py -v
```

Expected: PASS

**Step 2: Run broader voice/runtime regression**

Run:

```bash
pytest tests/backend/test_config_voice_api.py tests/backend/test_delivery_smoke_flow.py tests/backend/test_work_order_flow.py -v
```

Expected: PASS, or honest report of unrelated pre-existing failures

**Step 3: Update design notes if implementation differs**

If callback payload or runtime behavior differs from the design, update:

- `docs/plans/2026-05-23-hikvision-mainline-voice-design.md`

**Step 4: Commit**

```bash
git add docs/plans/2026-05-23-hikvision-mainline-voice-design.md
git commit -m "docs: align hikvision voice mainline design with implementation"
```

### Task 3: Follow-up hardening after the tip path is live

**Files:**
- Modify later: `backend/services/voice_service.py`
- Modify later: `backend/main.py`
- Modify later: `backend/models/alarm.py` or related persistence surfaces if needed
- Modify later: frontend voice feedback surfaces if operator visibility is expanded

**Step 1: Add failing tests for structured delivery result persistence**

Cover:

- alarm-triggered voice result recorded as camera speaker / local speaker / blocked
- failed camera delivery does not crash alarm flow

**Step 2: Verify RED**

Run the new targeted tests and watch them fail for missing persistence behavior.

**Step 3: Implement minimal persistence**

Persist structured voice delivery metadata in an operator-visible place without changing unrelated alarm semantics.

**Step 4: Verify GREEN**

Run the targeted tests plus existing voice/runtime regressions.

**Step 5: Commit**

```bash
git add relevant-files
git commit -m "feat: persist structured alarm voice delivery results"
```
