"""
Elevator state machine.

State flow:
IDLE -> RUNNING -> SUSPECT -> ALARM
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import time
from typing import Callable, Optional


class ElevatorState(Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    SUSPECT = "SUSPECT"
    ALARM = "ALARM"


class ElevatorEvent(Enum):
    DOOR_OPENED = "DOOR_OPENED"
    DOOR_CLOSED = "DOOR_CLOSED"
    MOVEMENT_DETECTED = "MOVEMENT_DETECTED"
    NO_MOVEMENT = "NO_MOVEMENT"
    PEOPLE_DETECTED = "PEOPLE_DETECTED"
    NO_PEOPLE = "NO_PEOPLE"
    TIMER_EXPIRED = "TIMER_EXPIRED"


@dataclass
class StateConfig:
    suspect_threshold: int = 90
    tip_notification_time: int = 20
    door_block_time: int = 60
    door_block_quiet_time: int = 0
    door_stable_time: int = 3
    alarm_cooldown: int = 120
    voice_cooling: int = 300
    motion_threshold: float = 0.5
    door_variance_threshold: float = 500.0
    consecutive_frames: int = 5
    people_absence_grace_time: float = 3.0
    uncertain_occupancy_confirm_time: float = 2.5
    occupancy_recovery_grace_time: float = 15.0
    door_cycle_window_seconds: int = 120
    door_cycle_count_threshold: int = 3
    door_cycle_cooldown: int = 120


@dataclass
class StateContext:
    elevator_id: str = ""
    state: ElevatorState = ElevatorState.IDLE
    trap_timer: float = 0.0
    door_timer: float = 0.0
    door_block_quiet_timer: float = 0.0
    door_stable_timer: float = 0.0
    people_absence_timer: float = 0.0
    uncertain_occupancy_timer: float = 0.0
    last_movement_time: float = 0.0
    last_alarm_time: float = 0.0
    last_voice_time: float = 0.0
    consecutive_door_closed: int = 0
    consecutive_door_open: int = 0
    is_door_locked: bool = False
    locked_reason: str = ""
    evidence_paused: bool = False
    evidence_pause_reason: str = ""
    occupancy_reconfirmation_required: bool = False
    occupancy_recovery_elapsed: float = 0.0
    occupancy_recovery_pending: bool = False
    door_evidence_state: str = "unknown"
    timer_reset_reason: str = ""
    timer_pause_reason: str = ""
    cabin_running_confirmed: bool = False
    person_activity: bool = False
    stop_reconfirmation_seconds: float = 0.0
    running_pause_pending: bool = False
    timer_reset_sequence: int = 0
    last_timer_reset: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "elevator_id": self.elevator_id,
            "state": self.state.value,
            "trap_timer": self.trap_timer,
            "door_timer": self.door_timer,
            "door_block_quiet_timer": self.door_block_quiet_timer,
            "people_absence_timer": self.people_absence_timer,
            "uncertain_occupancy_timer": self.uncertain_occupancy_timer,
            "is_door_locked": self.is_door_locked,
            "locked_reason": self.locked_reason,
            "evidence_paused": self.evidence_paused,
            "evidence_pause_reason": self.evidence_pause_reason,
            "occupancy_reconfirmation_required": self.occupancy_reconfirmation_required,
            "occupancy_recovery_elapsed": self.occupancy_recovery_elapsed,
            "occupancy_recovery_pending": self.occupancy_recovery_pending,
            "door_evidence_state": self.door_evidence_state,
            "timer_reset_reason": self.timer_reset_reason,
            'timer_reset_sequence': self.timer_reset_sequence,
            'last_timer_reset': dict(self.last_timer_reset),
            "timer_pause_reason": self.timer_pause_reason,
            "cabin_running_confirmed": self.cabin_running_confirmed,
            "person_activity": self.person_activity,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class StateMachine:
    """Runtime state machine for one elevator stream."""

    def __init__(self, elevator_id: str, config: Optional[StateConfig] = None):
        self.elevator_id = elevator_id
        self.config = config or StateConfig()
        self.context = StateContext(elevator_id=elevator_id)
        self.callbacks = {
            "on_state_change": [],
            "on_alarm": [],
            "on_door_block": [],
            "on_door_cycle": [],
            "on_notification": [],
            "on_voice": [],
        }
        self._door_cycle_elapsed_seconds = 0.0
        self._door_open_events = deque()
        self._last_door_cycle_alarm_at = -float("inf")
        self._door_phase = "unknown"
        self._door_phase_reopen_count = 0

    def register_callback(self, event: str, callback: Callable):
        if event in self.callbacks:
            self.callbacks[event].append(callback)

    def _emit(self, event: str, **kwargs):
        for callback in self.callbacks.get(event, []):
            try:
                callback(self.context, **kwargs)
            except Exception as exc:
                print(f"Callback error: {exc}")

    def _clear_trap_timer(self, reason):
        previous = self.context.trap_timer
        if previous > 0:
            self.context.timer_reset_sequence += 1
            self.context.last_timer_reset = dict(sequence=self.context.timer_reset_sequence,
                at=datetime.now().isoformat(), previous_seconds=previous, reason=reason,
                door_state=self.context.door_evidence_state,
                state=self.context.state.value,
                **getattr(self, '_decision_inputs', {}))
        self.context.trap_timer = 0.0
        self.context.timer_reset_reason = reason

    def _change_state(self, new_state: ElevatorState, reason: str = ""):
        if self.context.state != new_state:
            old_state = self.context.state
            self.context.state = new_state
            self.context.updated_at = datetime.now()
            self._emit("on_state_change", old_state=old_state, new_state=new_state, reason=reason)

    def update_door_status(
        self,
        is_door_open: bool,
        delta_seconds: float = 1.0,
        door_block_suppressed: bool = False,
        door_block_confirmed: bool = True,
        door_cycle_suppressed: bool = False,
        door_cycle_evidence_valid: Optional[bool] = None,
        door_state: Optional[str] = None,
        evidence_valid: bool = True,
        door_block_reason: str = "visible_stationary_target",
    ):
        normalized_door_state = self._normalize_door_state(door_state, is_door_open)
        self.context.door_evidence_state = normalized_door_state
        cycle_evidence_valid = evidence_valid if door_cycle_evidence_valid is None else bool(door_cycle_evidence_valid)
        if not cycle_evidence_valid:
            # Do not join phase fragments separated by an unavailable video
            # signal. A recovered stream must observe a complete new cycle.
            self._reset_door_cycle_tracking()
        else:
            self._door_cycle_elapsed_seconds += max(0.0, float(delta_seconds or 0.0))
            self._update_door_cycle_phase(
                normalized_door_state,
                delta_seconds=delta_seconds,
                suppressed=door_cycle_suppressed,
                explicit_phase=door_state is not None,
            )
        if not evidence_valid or normalized_door_state not in {"open", "closed"}:
            self._pause_evidence(
                "door_evidence_invalid" if not evidence_valid else f"door_{normalized_door_state}"
            )
            return

        self._resume_evidence()
        is_door_open = normalized_door_state == "open"
        if is_door_open:
            self.context.consecutive_door_open += 1
            self.context.consecutive_door_closed = 0
            self.context.door_stable_timer = 0.0
            # Count the valid open observations from the first sample, while
            # door-state confirmation and stationary confirmation run in parallel.
            self.context.door_timer += max(0.0, delta_seconds)
            if door_block_suppressed or not door_block_confirmed:
                self.context.door_block_quiet_timer = 0.0
            else:
                self.context.door_block_quiet_timer += max(0.0, delta_seconds)
            if self.context.consecutive_door_open >= self.config.consecutive_frames:
                if not self.context.is_door_locked:
                    self.context.is_door_locked = True
                    self.context.locked_reason = "door_opened"

                self._clear_trap_timer('door_opened')
                self._change_state(ElevatorState.IDLE, "door_opened")
                self.context.running_pause_pending = False
                self.context.stop_reconfirmation_seconds = 0.0
                self.context.people_absence_timer = 0.0
                self.context.uncertain_occupancy_timer = 0.0
                self.context.occupancy_recovery_pending = False
                self.context.occupancy_recovery_elapsed = 0.0
                if self.context.door_timer >= self.config.door_block_time:
                    if door_block_suppressed or not door_block_confirmed:
                        self.context.door_block_quiet_timer = 0.0
                        return

                    if self.context.door_block_quiet_timer >= self.config.door_block_quiet_time:
                        self._emit(
                            "on_door_block",
                            door_timer=self.context.door_timer,
                            quiet_timer=self.context.door_block_quiet_timer,
                            obstruction_reason=door_block_reason or "visible_stationary_target",
                        )
                        self.context.door_timer = 0.0
                        self.context.door_block_quiet_timer = 0.0
            return

        self.context.consecutive_door_closed += 1
        self.context.consecutive_door_open = 0

        if self.context.consecutive_door_closed < self.config.consecutive_frames:
            self.context.door_stable_timer = 0.0
            return

        if self.context.is_door_locked:
            self.context.door_stable_timer += delta_seconds
            if self.context.door_stable_timer >= self.config.door_stable_time:
                self.context.is_door_locked = False
                self.context.locked_reason = ""
                self.context.door_stable_timer = 0.0
                self.context.door_timer = 0.0
                self.context.door_block_quiet_timer = 0.0
            return

        self.context.door_timer = 0.0
        self.context.door_block_quiet_timer = 0.0

    def _normalize_door_state(self, door_state: Optional[str], is_door_open: bool) -> str:
        normalized = str(door_state or "").strip().lower()
        if normalized in {"open", "closed", "opening", "closing", "unknown"}:
            return normalized
        return "open" if is_door_open else "closed"

    def _pause_evidence(self, reason: str):
        self.context.timer_pause_reason = reason
        self.context.evidence_paused = True
        self.context.evidence_pause_reason = reason
        self.context.consecutive_door_open = 0
        self.context.consecutive_door_closed = 0
        self.context.door_block_quiet_timer = 0.0
        self.context.uncertain_occupancy_timer = 0.0

    def _resume_evidence(self):
        self.context.evidence_paused = False
        self.context.evidence_pause_reason = ""

    def _invalidate_occupancy_candidate(self):
        """Require fresh confirmed person evidence after a video outage."""
        if self.context.state == ElevatorState.ALARM:
            # Loss of camera/model evidence after an alarm isn't evidence of
            # rescue or departure. Preserve the observed timer for audit.
            self.context.timer_pause_reason = 'alarm_evidence_unavailable'
            return
        self.context.occupancy_reconfirmation_required = True
        self.context.occupancy_recovery_pending = False
        self.context.occupancy_recovery_elapsed = 0.0
        self._clear_trap_timer('occupancy_evidence_lost')
        self.context.people_absence_timer = 0.0
        self.context.uncertain_occupancy_timer = 0.0
        if self.context.state == ElevatorState.SUSPECT:
            self._change_state(ElevatorState.IDLE, "occupancy_evidence_lost")

    def _record_complete_door_cycle(self):
        window_seconds = max(1.0, float(getattr(self.config, "door_cycle_window_seconds", 120) or 120))
        threshold = max(1, int(getattr(self.config, "door_cycle_count_threshold", 3) or 3))
        cooldown = max(0.0, float(getattr(self.config, "door_cycle_cooldown", 120) or 0))
        now = self._door_cycle_elapsed_seconds
        self._door_open_events.append(now)

        while self._door_open_events and now - self._door_open_events[0] > window_seconds:
            self._door_open_events.popleft()

        cycle_count = len(self._door_open_events)
        if cycle_count < threshold:
            return

        if now - self._last_door_cycle_alarm_at < cooldown:
            return

        self._last_door_cycle_alarm_at = now
        self._emit(
            "on_door_cycle",
            cycle_count=cycle_count,
            window_seconds=window_seconds,
            threshold=threshold,
            phase="closed",
            reopen_count=self._door_phase_reopen_count,
        )

    def _update_door_cycle_phase(
        self,
        door_state: str,
        *,
        delta_seconds: float,
        suppressed: bool,
        explicit_phase: bool,
    ):
        if suppressed:
            self._reset_door_cycle_tracking()
            return
        if door_state == "unknown":
            return

        phase = self._door_phase
        if not explicit_phase:
            # Compatibility for callers that only expose a stable boolean state.
            if door_state == "open" and phase == "closed":
                phase = "opening"
            elif door_state == "closed" and phase == "open":
                phase = "closing"

        if door_state == "closed":
            if phase == "closing":
                self._door_phase = "closed"
                self._record_complete_door_cycle()
            elif phase in {"unknown", "closed"}:
                self._door_phase = "closed"
            else:
                self._door_phase = "closed"
            return

        if door_state == "opening":
            if phase == "closing":
                self._door_phase_reopen_count += 1
            self._door_phase = "opening" if phase in {"closed", "closing", "opening"} else "unknown"
            return

        if door_state == "open":
            if phase == "closing":
                self._door_phase_reopen_count += 1
            if phase in {"opening", "open"} or not explicit_phase:
                self._door_phase = "open"
            else:
                self._door_phase = "unknown"
            return

        if door_state == "closing":
            self._door_phase = "closing" if phase in {"open", "closing"} else "unknown"

    def _reset_door_cycle_tracking(self):
        self._door_open_events.clear()
        self._door_phase = "unknown"
        self._door_phase_reopen_count = 0

    def update_motion_status(self, is_moving: bool):
        if self.context.is_door_locked or self.context.evidence_paused:
            return

        current_time = time.time()
        if is_moving:
            self.context.last_movement_time = current_time
            if self.context.state == ElevatorState.SUSPECT:
                self._clear_trap_timer('cabin_running_confirmed')
                self.context.people_absence_timer = 0.0
                self.context.uncertain_occupancy_timer = 0.0
                self._change_state(ElevatorState.RUNNING, "movement_detected")

    def update_people_status(
        self,
        has_people: bool,
        occupancy_state: str | None = None,
        delta_seconds: float = 1.0,
    ):
        if self.context.is_door_locked:
            return

        if has_people:
            self.context.people_absence_timer = 0.0
            self.context.uncertain_occupancy_timer = 0.0
            return

        if self.context.state not in {ElevatorState.SUSPECT, ElevatorState.ALARM}:
            self.context.people_absence_timer = 0.0
            return

        normalized = str(occupancy_state or "").strip().lower()
        if normalized == "uncertain":
            self.context.people_absence_timer += max(0.0, float(delta_seconds or 0.0))
            self.context.timer_pause_reason = 'person_reconfirmation_pending'
            # Rebuilding temporal consensus after a door transition is not
            # proof that the person left. Preserve, but don't credit, this time.
            if self.context.people_absence_timer > self.config.occupancy_recovery_grace_time:
                self._invalidate_occupancy_candidate()
            return

        grace_time = max(0.0, float(getattr(self.config, "people_absence_grace_time", 0.0) or 0.0))
        if grace_time > 0.0:
            self.context.people_absence_timer += max(0.0, float(delta_seconds or 0.0))
            if self.context.people_absence_timer <= grace_time:
                return

        self._clear_trap_timer('people_left_confirmed')
        self.context.people_absence_timer = 0.0
        self.context.uncertain_occupancy_timer = 0.0
        self._change_state(ElevatorState.IDLE, "people_left")

    def update_uncertain_occupancy_status(
        self,
        occupancy_state: str | None,
        delta_seconds: float = 1.0,
    ) -> bool:
        normalized = str(occupancy_state or "").strip().lower()
        if normalized != "uncertain":
            self.context.uncertain_occupancy_timer = 0.0
            return False

        confirm_time = max(
            0.0,
            float(getattr(self.config, "uncertain_occupancy_confirm_time", 0.0) or 0.0),
        )
        self.context.uncertain_occupancy_timer += max(0.0, float(delta_seconds or 0.0))
        if self.context.uncertain_occupancy_timer < confirm_time:
            return False

        # Uncertain foreground is retained for diagnostics only. It must never
        # create a trapped-person candidate without positive person evidence.
        self.context.uncertain_occupancy_timer = min(
            self.context.uncertain_occupancy_timer,
            confirm_time,
        )
        return False

    def tick(self, delta_seconds: float = 1.0):
        if self.context.is_door_locked or self.context.evidence_paused:
            return

        current_time = time.time()
        if (
            self.context.consecutive_door_closed >= self.config.consecutive_frames
            and self.context.state in [ElevatorState.SUSPECT, ElevatorState.RUNNING]
        ):
            self.context.trap_timer += delta_seconds

            if (
                self.context.trap_timer >= self.config.tip_notification_time
                and self.context.trap_timer < self.config.tip_notification_time + delta_seconds
            ):
                self._emit("on_notification", notification_type="tip")

            if self.context.trap_timer >= self.config.suspect_threshold:
                if current_time - self.context.last_alarm_time > self.config.alarm_cooldown:
                    self._change_state(ElevatorState.ALARM, "trap_timeout")
                    self.context.last_alarm_time = current_time
                    self._emit("on_alarm")

    def process_frame(
        self,
        is_door_open: bool,
        is_moving: bool,
        has_people: bool,
        delta_seconds: float = 1.0,
        occupancy_state: str | None = None,
        door_block_suppressed: bool = False,
        door_block_confirmed: bool = True,
        door_cycle_suppressed: bool = False,
        door_cycle_evidence_valid: Optional[bool] = None,
        door_state: Optional[str] = None,
        evidence_valid: bool = True,
        occupancy_evidence_valid: bool = True,
        occupancy_recovery_allowed: bool = False,
        door_delta_seconds: float | None = None,
        cabin_running: bool | None = None,
        occupancy_held: bool = False,
        door_block_reason: str = "visible_stationary_target",
    ):
        self._decision_inputs = dict(has_people=bool(has_people), occupancy_state=occupancy_state,
            occupancy_evidence_valid=bool(occupancy_evidence_valid), door_evidence_valid=bool(evidence_valid),
            person_activity=bool(is_moving), cabin_running=bool(cabin_running) if cabin_running is not None else None)
        self.context.person_activity = bool(is_moving)
        # Production supplies independently verified cabin evidence. Legacy
        # callers retain their existing contract where is_moving meant cabin.
        is_moving = bool(is_moving if cabin_running is None else cabin_running)
        self.context.cabin_running_confirmed = is_moving
        self.context.timer_pause_reason = ''
        self.update_door_status(
            is_door_open,
            delta_seconds=delta_seconds if door_delta_seconds is None else door_delta_seconds,
            door_block_suppressed=door_block_suppressed,
            door_block_confirmed=door_block_confirmed,
            door_cycle_suppressed=door_cycle_suppressed,
            door_cycle_evidence_valid=door_cycle_evidence_valid,
            door_state=door_state,
            evidence_valid=evidence_valid,
            door_block_reason=door_block_reason,
        )

        if not occupancy_evidence_valid:
            can_pause = (
                occupancy_recovery_allowed and evidence_valid
                and self.context.door_evidence_state == "closed"
                and self.context.state == ElevatorState.SUSPECT
                and self.context.trap_timer > 0.0
            )
            if can_pause:
                self.context.occupancy_reconfirmation_required = True
                self.context.occupancy_recovery_pending = True
            else:
                self._invalidate_occupancy_candidate()

        if self.context.evidence_paused:
            self.context.updated_at = datetime.now()
            return self.context

        if self.context.is_door_locked:
            return self.context

        if is_moving:
            if cabin_running is not None:
                self.context.running_pause_pending = True
                self.context.stop_reconfirmation_seconds = 0.0
                self.context.timer_pause_reason = 'cabin_running_confirmed'
                return self.context

        if self.context.running_pause_pending:
            if has_people and occupancy_evidence_valid and self.context.door_evidence_state == 'closed' and not occupancy_held:
                self.context.stop_reconfirmation_seconds += max(0.0, delta_seconds)
            else:
                self.context.stop_reconfirmation_seconds = 0.0
            if self.context.stop_reconfirmation_seconds < 2.0:
                self.context.timer_pause_reason = 'stopped_reconfirmation_pending'
                if occupancy_state == 'none' and occupancy_evidence_valid:
                    self.update_people_status(False, occupancy_state='none', delta_seconds=delta_seconds)
                return self.context
            self.context.running_pause_pending = False
            self.context.stop_reconfirmation_seconds = 0.0
            delta_seconds = 0.0

        if occupancy_held:
            # Retain an established candidate through a brief pose transition,
            # but never credit unobserved seconds or allow an alarm on a hold.
            self.context.timer_pause_reason = 'person_temporarily_held'
            return self.context

        self.update_motion_status(is_moving)
        if self.context.occupancy_recovery_pending:
            self.context.occupancy_recovery_elapsed += max(0.0, float(delta_seconds or 0.0))
            if (
                is_moving or occupancy_state == "none"
                or self.context.occupancy_recovery_elapsed > self.config.occupancy_recovery_grace_time
            ):
                self._invalidate_occupancy_candidate()
            elif has_people and occupancy_evidence_valid:
                self.context.occupancy_recovery_pending = False
                self.context.occupancy_recovery_elapsed = 0.0
                self.context.occupancy_reconfirmation_required = False
                # Reconfirmation time is unobserved, never credit it to the alarm clock.
                delta_seconds = 0.0
            else:
                self.context.updated_at = datetime.now()
                return self.context
        if self.context.occupancy_reconfirmation_required:
            if has_people:
                self.context.occupancy_reconfirmation_required = False
            else:
                self.context.uncertain_occupancy_timer = 0.0
                self.context.updated_at = datetime.now()
                return self.context

        if not occupancy_evidence_valid:
            self.context.timer_pause_reason = 'occupancy_evidence_invalid'
            self.context.uncertain_occupancy_timer = 0.0
            self.context.updated_at = datetime.now()
            return self.context
        effective_has_people = self._resolve_has_people(has_people, occupancy_state)

        if self.context.state == ElevatorState.IDLE:
            if not is_door_open and is_moving:
                self._change_state(ElevatorState.RUNNING, "movement_detected")
                self._clear_trap_timer('cabin_running_confirmed')
                self.context.people_absence_timer = 0.0
                self.context.uncertain_occupancy_timer = 0.0
            elif not is_door_open and not is_moving and effective_has_people:
                self._change_state(ElevatorState.SUSPECT, "people_detected")
                self.context.people_absence_timer = 0.0
                self.context.uncertain_occupancy_timer = 0.0
            elif not is_door_open and not is_moving:
                self.update_uncertain_occupancy_status(
                    occupancy_state,
                    delta_seconds=delta_seconds,
                )
            else:
                self.context.uncertain_occupancy_timer = 0.0

        elif self.context.state == ElevatorState.RUNNING:
            if not is_moving:
                if effective_has_people:
                    self._change_state(ElevatorState.SUSPECT, "people_detected_after_stop")
                    self.context.people_absence_timer = 0.0
                    self.context.uncertain_occupancy_timer = 0.0
                else:
                    self._change_state(ElevatorState.IDLE, "stopped_without_people")
                    self.context.uncertain_occupancy_timer = 0.0
            self.update_people_status(
                effective_has_people,
                occupancy_state=occupancy_state,
                delta_seconds=delta_seconds,
            )

        elif self.context.state == ElevatorState.SUSPECT:
            self.update_people_status(
                effective_has_people,
                occupancy_state=occupancy_state,
                delta_seconds=delta_seconds,
            )
            if self.context.state == ElevatorState.SUSPECT and effective_has_people:
                self.tick(delta_seconds)

        elif self.context.state == ElevatorState.ALARM:
            self.update_people_status(effective_has_people, occupancy_state=occupancy_state,
                                      delta_seconds=delta_seconds)
            if is_door_open:
                self._change_state(ElevatorState.IDLE, "alarm_cleared")
                self.context.people_absence_timer = 0.0
                self.context.uncertain_occupancy_timer = 0.0

        self.context.updated_at = datetime.now()
        return self.context

    def _resolve_has_people(self, has_people: bool, occupancy_state: str | None = None) -> bool:
        # Raw occupancy classification is diagnostic only. The monitor passes
        # a temporal-consensus decision through ``has_people``; allowing the
        # raw state to override it would let a single frame enter SUSPECT.
        return bool(has_people)

    def get_status(self) -> dict:
        return {
            "elevator_id": self.elevator_id,
            "state": self.context.state.value,
            "trap_timer": self.context.trap_timer,
            "door_timer": self.context.door_timer,
            "door_block_quiet_timer": self.context.door_block_quiet_timer,
            "people_absence_timer": self.context.people_absence_timer,
            "uncertain_occupancy_timer": self.context.uncertain_occupancy_timer,
            "is_door_locked": self.context.is_door_locked,
            "locked_reason": self.context.locked_reason,
            "evidence_paused": self.context.evidence_paused,
            "evidence_pause_reason": self.context.evidence_pause_reason,
            "occupancy_reconfirmation_required": self.context.occupancy_reconfirmation_required,
            "occupancy_recovery_pending": self.context.occupancy_recovery_pending,
            "occupancy_recovery_elapsed": self.context.occupancy_recovery_elapsed,
            "door_evidence_state": self.context.door_evidence_state,
            "timer_reset_reason": self.context.timer_reset_reason,
            'timer_reset_sequence': self.context.timer_reset_sequence,
            'last_timer_reset': dict(self.context.last_timer_reset),
            "timer_pause_reason": self.context.timer_pause_reason,
            "cabin_running_confirmed": self.context.cabin_running_confirmed,
            "person_activity": self.context.person_activity,
            "door_cycle_phase": self._door_phase,
            "door_cycle_reopen_count": self._door_phase_reopen_count,
            "door_cycle_completed_count": sum(
                event >= self._door_cycle_elapsed_seconds - max(1.0, float(self.config.door_cycle_window_seconds))
                for event in self._door_open_events
            ),
            "is_alarming": self.context.state == ElevatorState.ALARM,
            "updated_at": self.context.updated_at.isoformat(),
        }

    def reset(self):
        self.context = StateContext(elevator_id=self.elevator_id)
        self._door_cycle_elapsed_seconds = 0.0
        self._door_open_events.clear()
        self._last_door_cycle_alarm_at = -float("inf")
        self._door_phase = "unknown"
        self._door_phase_reopen_count = 0
