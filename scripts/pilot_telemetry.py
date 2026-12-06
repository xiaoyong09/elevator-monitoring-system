"""Bounded, numeric/enum-only diagnostics sampled outside the video loop."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import threading
import time


def sample_monitor(identifier, monitor) -> dict:
    stats = monitor.get_latest_stats() or {}
    occupancy = stats.get("occupancy") or {}
    ai = occupancy.get("ai") or {}
    consensus = stats.get("evidence_consensus") or {}
    state = stats.get("state") or {}
    door = stats.get("door") or {}
    doorway = stats.get('doorway') or {}
    closure = stats.get('failed_closure') or {}
    running = (stats.get('motion') or {}).get('running_evidence') or {}
    reset = state.get('last_timer_reset') or {}
    quality = running.get('floor_quality') or {}
    numeric = lambda payload, keys: {k: payload[k] for k in keys if isinstance(payload.get(k), (int, float, bool))}
    enum = lambda value, allowed: value if value in allowed else "unknown"
    return {
        "sampled_at": datetime.now().isoformat(timespec="milliseconds"),
        "channel": hashlib.sha256(str(identifier).encode()).hexdigest()[:10],
        "running": bool(monitor.is_running()), "fps": monitor._stats.get("fps", 0),
        "frame_age_seconds": monitor._get_last_frame_age_seconds(),
        "pipeline": {"stage": enum(monitor._pipeline_timing.get("stage"), {"capture", "processing", "idle"}),
                     **numeric(monitor._pipeline_timing, ("capture_read_ms", "process_frame_ms", "frame_interval_seconds", "processing_gap", "stage_started_at"))},
        "door": {"state": enum(door.get("state"), {"open", "closed", "opening", "closing", "unknown"}),
                 **numeric(door, ("variance", "evidence_valid", 'hysteresis_band', 'close_threshold', 'threshold', 'consecutive_open', 'consecutive_closed'))},
        'doorway': numeric(doorway, ('baseline_verified', 'baseline_required', 'active', 'target_ratio', 'activity_ratio', 'stationary_seconds', 'stationary_target')),
        'failed_closure': numeric(closure, ('failed_closure_count', 'unclosed_seconds', 'quiet_seconds', 'object_identified')),
        'running_evidence': {**numeric(running, ('confirmed', 'candidate_seconds', 'structural_support', 'eligible_region_count', 'configured_region_count', 'direction_coherence', 'configured', 'person_activity')),
                             'region_status': enum(running.get('region_status'), {'not_configured', 'eligible', 'no_qualified_regions'}),
                             'rejected_regions': numeric(running.get('rejected_regions') or {}, ('invalid', 'inactive', 'person_overlap', 'direction_missing', 'low_confidence')),
                             'floor_quality': {**numeric(quality, ('width', 'height', 'source_width', 'source_height', 'sharpness', 'contrast')),
                                               'assessment': enum(quality.get('assessment'), {'unusable', 'too_small', 'low_detail', 'requires_visual_check'})},
                             'source': enum(running.get('source'), {'floor_display_temporal', 'unavailable'})},
        "ai": {"status": enum(ai.get("status"), {"inferred", "inference_error", "reset", "not_started", "model_missing", "expired"}),
               **numeric(ai, ("person_count", "confirmed_person_count", 'count_eligible_person_count', 'reviewed_person_count', 'count_candidate', 'count_review_pending', "confidence", "inference_ms", "submitted_at", "updated_at"))},
        "consensus": {"state": enum(consensus.get("state"), {"confirmed", "reviewing", "observing", "idle", "empty", "unavailable", 'held'}),
                      "reason": enum(consensus.get("reason"), {"scene_or_door_evidence_invalid", "person_model_source_required", "ai_source_timestamp_expired_or_invalid", "ai_timestamp_regressed", "occupancy_state_invalid"}),
                      **numeric(consensus, ("ai_fresh", "sample_count", "positive_duration_seconds", "review_ratio", 'held', 'hold_age_seconds'))},
        "state": {"state": enum(state.get("state"), {"IDLE", "RUNNING", "SUSPECT", "ALARM"}),
                  'timer_reset_reason': enum(state.get('timer_reset_reason'), {'door_opened', 'people_left_confirmed', 'occupancy_evidence_lost'}),
                  'timer_pause_reason': enum(state.get('timer_pause_reason'), {'cabin_running_confirmed', 'stopped_reconfirmation_pending', 'person_temporarily_held', 'person_reconfirmation_pending', 'occupancy_evidence_invalid', 'alarm_evidence_unavailable', 'door_opening', 'door_closing', 'door_unknown', 'door_evidence_invalid'}),
                  'last_timer_reset': {**numeric(reset, ('sequence', 'previous_seconds', 'has_people', 'occupancy_evidence_valid', 'door_evidence_valid', 'person_activity', 'cabin_running')),
                      'reason': enum(reset.get('reason'), {'door_opened', 'people_left_confirmed', 'occupancy_evidence_lost', 'cabin_running_confirmed'}),
                      'door_state': enum(reset.get('door_state'), {'open', 'closed', 'opening', 'closing', 'unknown'}),
                      'occupancy_state': enum(reset.get('occupancy_state'), {'person', 'none', 'uncertain', 'unknown'})},
                  "door_cycle_phase": enum(state.get("door_cycle_phase"), {"open", "closed", "opening", "closing", "unknown"}),
                  **numeric(state, ("trap_timer", "door_timer", 'timer_reset_sequence', 'door_block_quiet_timer', "occupancy_recovery_pending", "occupancy_recovery_elapsed", "door_cycle_completed_count", "door_cycle_reopen_count"))},
    }


class PilotTelemetry:
    def __init__(self, runtime: Path, get_monitors):
        self.path = runtime / "logs/video-only/monitor-telemetry.jsonl"
        self.get_monitors = get_monitors
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="pilot-telemetry")

    def start(self):
        self.thread.start()

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=2)

    def _run(self):
        while not self.stop_event.is_set():
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > 8 * 1024 * 1024:
                    self.path.replace(self.path.with_suffix(".previous.jsonl"))
                monitors = self.get_monitors().copy()
                with self.path.open("a", encoding="utf-8") as stream:
                    for identifier, monitor in monitors.items():
                        stream.write(json.dumps(sample_monitor(identifier, monitor), ensure_ascii=True, allow_nan=False) + "\n")
            except Exception:
                # Diagnostics must not stop monitoring or expose camera errors/secrets.
                pass
            self.stop_event.wait(1.0)
