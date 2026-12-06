# Camera Talkback Delivery Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a real camera-side voice delivery path for field testing so trap-soothing and door-block warnings can be delivered through supported cameras instead of only the local PC speaker.

**Architecture:** Refactor `VoiceService` into a small dispatcher that renders audio, resolves a vendor-specific talkback adapter, attempts camera delivery first, and falls back safely when needed. Start with a real Hikvision-compatible local adapter, route Hikvision-compatible Ezviz devices through the same path when possible, and return truthful blocked statuses for Dahua when direct delivery is not yet available.

**Tech Stack:** Python 3.12, FastAPI, httpx, pyttsx3, audioop, Pytest, Vue 3

---

### Task 1: Lock the expected delivery contract with failing backend tests

**Files:**
- Create: `tests/backend/test_voice_service_talkback.py`
- Modify: `tests/backend/test_config_voice_api.py`

**Step 1: Write the failing tests**

Add tests that prove:

- `VoiceService.play_test_message(..., elevator=...)` routes a Hikvision elevator to a camera adapter instead of local-only playback
- trap and door-block presets can reuse the same camera delivery path
- camera delivery failures return structured status without raising
- a blocked Dahua path returns a truthful vendor-specific failure reason
- a Hikvision-compatible Ezviz RTSP address can reuse the Hikvision-compatible adapter path

Example test skeleton:

```python
def test_play_test_message_prefers_camera_adapter_for_hikvision():
    elevator = make_elevator(rtsp_url="rtsp://admin:pwd@192.168.1.10:554/Streaming/Channels/101")
    service = VoiceService(enabled=True)
    service._renderer = FakeRenderer()
    service._adapter_registry = {"hikvision_isapi_talkback": FakeAdapter(success=True)}

    result = service.play_test_message("test", synchronous=True, elevator=elevator)

    assert result["accepted"] is True
    assert result["delivery_target"] == "camera_speaker"
    assert result["camera_delivery_status"] == "delivered"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_voice_service_talkback.py tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

Expected: FAIL because the current implementation only supports local playback and has no adapter execution path.

**Step 3: Write minimal implementation**

- Introduce delivery-result shape expectations in `VoiceService`
- Add enough seams for renderer/adapter injection so the tests can target camera routing behavior

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_voice_service_talkback.py tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

### Task 2: Add the talkback adapter abstraction and Hikvision-compatible local path

**Files:**
- Create: `backend/services/camera_talkback.py`
- Modify: `backend/services/voice_service.py`
- Test: `tests/backend/test_voice_service_talkback.py`

**Step 1: Write the failing tests**

Add tests that prove:

- adapter selection uses the evaluated `camera_adapter_key`
- the Hikvision-compatible adapter receives parsed device connection info
- structured success/failure payloads are normalized back into `VoiceService`

Example test skeleton:

```python
def test_hikvision_adapter_receives_parsed_rtsp_credentials():
    info = parse_rtsp_connection("rtsp://admin:pwd@192.168.1.10:554/Streaming/Channels/101")
    assert info.username == "admin"
    assert info.password == "pwd"
    assert info.host == "192.168.1.10"
    assert info.port == 554
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

Expected: FAIL because no adapter module or RTSP connection parsing exists.

**Step 3: Write minimal implementation**

- Add `CameraTalkbackAdapter` base class
- Add `TalkbackRequest` / `TalkbackResult` data structures
- Add `HikvisionISAPITalkbackAdapter`
- Parse RTSP credentials and host data from the configured elevator
- Register the Hikvision adapter under `hikvision_isapi_talkback`
- Route Hikvision-compatible Ezviz LAN devices through the same adapter when the inferred protocol is local-Hikvision compatible

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

### Task 3: Render preset text into adapter-ready audio and protect runtime stability

**Files:**
- Modify: `backend/services/voice_service.py`
- Modify: `backend/services/camera_talkback.py`
- Test: `tests/backend/test_voice_service_talkback.py`

**Step 1: Write the failing tests**

Add tests that prove:

- preset text is rendered once into a temporary WAV/PCM asset before adapter delivery
- camera delivery exceptions are captured as structured errors
- timeouts or adapter failures do not crash the caller
- failed camera delivery can fall back to local speaker when runtime is available

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

Expected: FAIL because rendering, adapter execution, timeout handling, and fallback behavior are not separated yet.

**Step 3: Write minimal implementation**

- Add a small audio-render helper in `VoiceService`
- Guard camera delivery with a lock and bounded timeout
- Normalize delivery states such as:
  - `delivered`
  - `delivery_failed`
  - `vendor_blocked`
  - `nvr_required`
  - `fallback_local_played`

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

### Task 4: Route real alarm-triggered speech through the same delivery pipeline

**Files:**
- Modify: `backend/main.py`
- Modify: `backend/services/voice_service.py`
- Test: `tests/backend/test_voice_service_talkback.py`

**Step 1: Write the failing tests**

Add tests that prove:

- trap alarm delivery uses the selected elevator context instead of a global local-only preset call
- door-block alarm delivery uses the selected elevator context instead of a global local-only preset call

Example test skeleton:

```python
def test_alarm_delivery_uses_elevator_context():
    result = service.speak_trap_alarm(elevator=elevator)
    assert result is True
    assert fake_adapter.calls[0].preset_key == "trap_warning"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

Expected: FAIL because the current alarm methods do not accept or use elevator context.

**Step 3: Write minimal implementation**

- Update `VoiceService.speak_trap_alarm()` and `VoiceService.speak_door_block()` to accept an optional elevator
- Update `backend/main.py` alarm callback to pass `event.alarm.elevator_id` context through the elevator service lookup

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

### Task 5: Keep frontend diagnostics truthful for delivered / blocked / fallback states

**Files:**
- Modify: `frontend/src/utils/voiceTestFeedback.js`
- Modify: `frontend/src/utils/voiceTestFeedback.test.js`

**Step 1: Write the failing tests**

Add tests that prove the frontend can clearly label:

- camera-side success
- camera-side failure with local fallback
- blocked Dahua delivery that still requires NVR / SDK

**Step 2: Run test to verify it fails**

Run: `node --test frontend/src/utils/voiceTestFeedback.test.js`

Expected: FAIL because the current labels only model diagnostics-only statuses.

**Step 3: Write minimal implementation**

- Add labels for `camera_speaker`, `delivered`, `delivery_failed`, `fallback_local_played`, `nvr_required`
- Update the toast and banner logic to distinguish real camera success from local-only success

**Step 4: Run test to verify it passes**

Run: `node --test frontend/src/utils/voiceTestFeedback.test.js`

### Task 6: Run regression verification

**Files:**
- Create: `tests/backend/test_voice_service_talkback.py`
- Modify: `tests/backend/test_config_voice_api.py`
- Modify: `frontend/src/utils/voiceTestFeedback.test.js`

**Step 1: Run targeted backend voice tests**

Run: `pytest tests/backend/test_voice_service_talkback.py tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

**Step 2: Run targeted frontend feedback tests**

Run: `node --test frontend/src/utils/voiceTestFeedback.test.js`

**Step 3: Run full backend regression**

Run: `pytest tests/backend -q --basetemp .pytest_tmp`

**Step 4: Record remaining field risks**

- Dahua direct camera-side talkback may still require NVR or vendor SDK for this model
- Ezviz cloud-only mode still needs a dedicated cloud talkback adapter if local compatibility is absent
- Real-device codec quirks may require one more round of format tuning after the first on-site validation
