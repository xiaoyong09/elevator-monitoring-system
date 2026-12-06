# Voice Capability Matrix Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Expose truthful vendor-specific voice delivery diagnostics so the field team can see the required talkback route and blockers for each camera vendor.

**Architecture:** Keep local TTS playback unchanged, but refactor `VoiceService` to return a formal vendor capability matrix and update the settings page to render the new structured diagnostics.

**Tech Stack:** Python, FastAPI, Vue 3, Element Plus, Vitest, pytest

---

### Task 1: Add failing backend capability routing tests

**Files:**
- Modify: `tests/backend/test_config_voice_api.py`

**Step 1: Write the failing tests**

- Add one Dahua test that expects a vendor-specific adapter key and route.
- Add one Ezviz test that expects a cloud-only blocked status.
- Add one no-audio test that expects explicit missing prerequisites.

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

Expected: FAIL because the API does not yet return the richer routing fields.

### Task 2: Add failing frontend feedback tests

**Files:**
- Modify: `frontend/src/utils/voiceTestFeedback.test.js`

**Step 1: Write the failing tests**

- Assert normalization of route strategy, protocol family, adapter key, and
  prerequisite lists.
- Assert Ezviz cloud-path diagnostics produce visible capability guidance.

**Step 2: Run tests to verify they fail**

Run: `npm.cmd test -- voiceTestFeedback.test.js`

Expected: FAIL because the helper does not yet normalize or label the new
fields.

### Task 3: Implement backend capability matrix refactor

**Files:**
- Modify: `backend/services/voice_service.py`

**Step 1: Add a vendor capability matrix**

Define the route strategy, protocol family, delivery mode, adapter key,
prerequisites, and vendor-specific actions for Hikvision, Dahua, and Ezviz.

**Step 2: Add a capability evaluator**

Derive the final blocked reason from:
- selected elevator presence
- declared audio support
- inferred vendor
- vendor route type
- current adapter availability

**Step 3: Run backend tests**

Run: `pytest tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

Expected: PASS

### Task 4: Update frontend feedback normalization and rendering

**Files:**
- Modify: `frontend/src/utils/voiceTestFeedback.js`
- Modify: `frontend/src/views/Settings.vue`

**Step 1: Normalize new capability fields**

Map the new route and prerequisite fields into the frontend feedback object.

**Step 2: Render the capability matrix in settings**

Show the vendor route, protocol family, adapter key, required prerequisites,
and missing items in a clear operator-facing block.

**Step 3: Run frontend tests**

Run: `npm.cmd test -- voiceTestFeedback.test.js`

Expected: PASS

### Task 5: Final verification

**Files:**
- Modify: none expected

**Step 1: Run backend verification**

Run: `pytest -q --basetemp .pytest_tmp`

Expected: PASS

**Step 2: Run frontend verification**

Run: `npm.cmd test`

Expected: PASS

**Step 3: Run frontend build**

Run: `npm.cmd run build`

Expected: PASS
