"""Expiring office rehearsal sessions; shares voice dispatch but never emits alarms."""
from __future__ import annotations
from copy import deepcopy
import threading
import time
import uuid

from .voice_dispatcher import EVENT_PRESETS, TERMINAL


class VoiceLabService:
    def __init__(self, runtime):
        self.runtime = runtime
        self.sessions = {}
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True, name='voice-lab-reminders')
        self.thread.start()

    def create(self, elevator, target, reminders=False, interval=60):
        service = self.runtime.voice_service
        if not service or not service.enabled:
            raise ValueError('voice_disabled')
        with self.lock:
            self._expire()
            if len(self.sessions) >= 32:
                # Only discard stopped/expired history. Never cancel another
                # operator's active rehearsal merely to make room.
                oldest = next((key for key, s in self.sessions.items() if not s['active']), None)
                if oldest is None:
                    raise ValueError('too_many_test_sessions')
                self.sessions.pop(oldest)
            identifier = uuid.uuid4().hex
            session = dict(id=identifier, device_id=elevator.id, device_name=elevator.name,
                target=target, created_at=time.time(), expires_at=time.time()+900,
                active=True, event=None, reminders=reminders, reminder_interval=interval,
                expires_monotonic=time.monotonic()+900,
                reminder_count=0, next_reminder=None, jobs=[], audit=[], service=service,
                elevator=deepcopy(elevator), dispatcher=service.get_dispatcher())
            self.sessions[identifier] = session
            self._audit(session, 'session_created')
            return self.get(identifier)

    def _audit(self, session, action):
        session['audit'].append(dict(at=time.time(), action=action))
        session['audit'] = session['audit'][-100:]

    def _session(self, identifier):
        session = self.sessions[identifier]
        if (time.time() >= session['expires_at'] or time.monotonic() >= session['expires_monotonic']
                or self.runtime.voice_service is not session['service']):
            self._stop(session, 'expired_or_voice_settings_changed')
        return session

    def get(self, identifier):
        with self.lock:
            s = self._session(identifier)
            public = {key: deepcopy(s[key]) for key in ('id', 'device_id', 'device_name', 'target', 'created_at',
                'expires_at', 'active', 'event', 'reminders', 'reminder_interval', 'reminder_count', 'audit')}
            public['jobs'] = []
            for job_id in s['jobs']:
                try:
                    public['jobs'].append(s['dispatcher'].get(job_id))
                except KeyError:
                    pass
            public.update(simulated=True, production_alarm_created=False, work_order_created=False,
                          push_sent=False, actual_audio_requires_confirmation=True)
            return public

    def trigger(self, identifier, event, *, prepare=False):
        with self.lock:
            s = self._session(identifier)
            if not s['active']:
                raise ValueError('test_session_stopped')
            if event in {'door_opened', 'stop'}:
                self._stop(s, event)
                return self.get(identifier)
            if event not in EVENT_PRESETS:
                raise ValueError('invalid_test_event')
            job = s['dispatcher'].submit(event, elevator=s['elevator'], target=s['target'],
                                        scope='lab:'+identifier, simulated=True, prepare=prepare)
            if job['id'] not in s['jobs']:
                s['jobs'] = (s['jobs']+[job['id']])[-100:]
            self._audit(s, ('prepare:' if prepare else 'trigger:')+event)
            if not prepare:
                s['event'] = event
                if event == 'trap_alarm' and s['reminders'] and not job.get('deduplicated'):
                    s['reminder_count'] = 0
                    s['next_reminder'] = time.monotonic()+s['reminder_interval']
            return self.get(identifier)

    def confirm(self, identifier, job_id, heard, first_audio_ms=None, playback_complete=None, quality='unknown', note=''):
        with self.lock:
            s = self._session(identifier)
            if job_id not in s['jobs']:
                raise KeyError(job_id)
            dispatcher = s['dispatcher']
            with dispatcher.condition:
                public = dispatcher.jobs[job_id]['public']
                if public['status'] not in TERMINAL or public['prepare']:
                    raise ValueError('test_job_not_finished')
                public.update(audible_confirmed=heard, audible_confirmed_at=time.time(),
                              playback_complete=playback_complete if heard else False,
                              playback_quality=quality if heard else 'unknown', feedback_note=note,
                              first_audio_ms=first_audio_ms if heard else None,
                              first_audio_source='operator_measurement' if first_audio_ms is not None and heard else None)
            self._audit(s, 'audible_confirmed' if heard else 'not_heard')
            return self.get(identifier)

    def _stop(self, session, reason):
        if session['active']:
            session['active'] = False
            session['next_reminder'] = None
            session['dispatcher'].cancel('lab:'+session['id'])
            self._audit(session, reason)

    def stop(self, identifier, reason='stop'):
        with self.lock:
            self._stop(self._session(identifier), reason)
            return self.get(identifier)

    def _expire(self):
        for identifier in list(self.sessions):
            self._session(identifier)

    def tick(self):
        with self.lock:
            self._expire()
            for s in self.sessions.values():
                if (s['active'] and s['event'] == 'trap_alarm' and s['next_reminder'] is not None
                        and time.monotonic() >= s['next_reminder']):
                    if s['reminder_count'] >= 3:
                        s['next_reminder'] = None
                        continue
                    try:
                        self.trigger(s['id'], 'trap_reminder')
                        # Reminder delivery must not change the active trap event.
                        s['event'] = 'trap_alarm'
                        s['reminder_count'] += 1
                        s['next_reminder'] = time.monotonic()+s['reminder_interval']
                    except (ValueError, RuntimeError):
                        self._stop(s, 'reminder_failed')

    def _loop(self):
        while not self.stop_event.wait(.2):
            self.tick()

    def close(self):
        self.stop_event.set()
        with self.lock:
            for s in self.sessions.values():
                self._stop(s, 'service_stopped')

