# Field Feedback Stability Hardening Design

**Goal:** Reduce field-test stalls and false door alarms outside the person-detection path.

**Scope:** Snapshot download reliability, ROI canvas alignment, alarm action responsiveness, RTSP diagnostics hardening, and door-block second confirmation.

**Design:**

- Snapshot download will use a bounded request, clear failure messages, and stale-frame fallback for operator evidence. The backend snapshot endpoint will accept an explicit stale-frame fallback and return frame timing headers when available.
- ROI editing will keep the canvas aligned to the displayed image, including centered and scrollable onboarding layouts. ROI coordinates remain stored in source-frame coordinates.
- Alarm handling will update the local row immediately and refresh slower list/trend data in the background so the operator is not blocked by video or statistics load.
- Door-block alarms will require a quiet confirmation period after the configured open-door timeout. If the door area still shows passenger flow or uncertain/person occupancy, the timer is held and the alarm is delayed.
- Diagnostics will expose frame age and ROI quality issues so the site team can separate video-stream problems from business alarms.

**Validation:** Add focused backend and frontend tests for stale snapshot fallback, door-block suppression, ROI canvas alignment, and download helper behavior. Then run targeted tests, full backend tests where practical, frontend unit tests, and production build before packaging.
