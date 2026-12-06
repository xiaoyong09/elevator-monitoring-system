"""Bounded shared alarm/test speech dispatch; no alarm, notification or work-order writes."""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import hashlib
import heapq
import json
from pathlib import Path
import tempfile
import threading
import time
import uuid
import io
import wave

from .camera_talkback import TalkbackRequest, parse_rtsp_connection
from .voice_transport_diagnostics import public_transport, interrupted_outcome

EVENT_PRESETS = {
    'trap_alarm': 'trap_warning', 'trap_reminder': 'trap_reminder',
    'comfort': 'trap_tip', 'door_block': 'door_block', 'door_obstruction': 'door_block',
    'smoking': 'smoking',
}
PRIORITIES = {'trap_alarm': 0, 'door_obstruction': 10, 'door_block': 10, 'comfort': 20, 'trap_reminder': 25, 'smoking': 50}
TERMINAL = {'sent', 'played', 'failed', 'cancelled', 'expired', 'ready', 'unconfirmed'}


class SpeechAssets:
    """Memory-only, bounded audio cache; config/text changes invalidate by key."""

    def __init__(self, service):
        self.service = service
        self.cache = OrderedDict()
        self.lock = threading.Lock()
        self.key_locks = {}

    def get(self, text, preset, cancel, deadline):
        service = self.service
        signature = (text, preset, service._volume, service.tts_provider, service.engine,
                     service.custom_tts_voice_id, service.custom_tts_speed, service.custom_tts_format,
                     service.custom_tts_endpoint, service.custom_tts_api_key, id(service._camera_audio_renderer))
        key = hashlib.sha256(repr(signature).encode()).hexdigest()
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key], True
            render_lock = self.key_locks.setdefault(key, threading.Lock())
        while not render_lock.acquire(timeout=.05):
            check_active(cancel, deadline)
        try:
            check_active(cancel, deadline)
            with self.lock:
                if key in self.cache:
                    return self.cache[key], True
            path = None
            try:
                renderer = service._camera_audio_renderer
                if callable(getattr(renderer, 'render_controlled', None)):
                    path = Path(renderer.render_controlled(text=text, preset_key=preset, cancel=cancel, deadline=deadline))
                else:
                    path = Path(renderer.render(text=text, preset_key=preset))
                blob = path.read_bytes()
                if not blob or len(blob) > 8 * 1024 * 1024:
                    raise ValueError('invalid_audio_asset')
                asset = (blob, path.suffix)
            finally:
                if path is not None:
                    service._cleanup_camera_audio_asset(path)
            check_active(cancel, deadline)
            with self.lock:
                self.cache[key] = asset
                while len(self.cache) > 32 or sum(len(a[0]) for a in self.cache.values()) > 16 * 1024 * 1024:
                    self.cache.popitem(last=False)
            return asset, False
        finally:
            render_lock.release()


def check_active(cancel, deadline):
    if cancel.is_set():
        raise InterruptedError('cancelled')
    if time.monotonic() >= deadline:
        raise TimeoutError('expired')


class VoiceDispatcher:
    def __init__(self, service, *, workers=4, max_pending=32):
        self.service = service
        self.assets = SpeechAssets(service)
        self.condition = threading.Condition(threading.RLock())
        self.pending = []
        self.jobs = OrderedDict()
        self.busy_targets = set()
        self.max_pending = max_pending
        self.closed = False
        self.threads = [threading.Thread(target=self._worker, args=(i == 0 and workers > 1,), daemon=True, name=f'voice-dispatch-{i}')
                        for i in range(workers)]
        for thread in self.threads:
            thread.start()

    def submit(self, event, *, elevator=None, target='camera_speaker', scope='', simulated=False,
               prepare=False, on_complete=None):
        if event not in EVENT_PRESETS or target not in {'camera_speaker', 'local_speaker'}:
            raise ValueError('invalid_voice_event_or_target')
        preset = EVENT_PRESETS[event]
        identifier = str(getattr(elevator, 'id', '') or '')
        if target == 'camera_speaker' and not identifier:
            raise ValueError('camera_target_required')
        text = self.service.preset_messages[preset]
        if simulated:
            text = '现在进行电梯语音模拟测试。' + text
        scope = scope or f'formal:{identifier}'
        priority = (60 if prepare else PRIORITIES[event] + (30 if simulated else 0))
        now = time.monotonic()
        with self.condition:
            if self.closed:
                raise RuntimeError('voice_dispatcher_stopped')
            if event == 'smoking' and not prepare and any(
                existing['target_key'] == self._target_key(elevator, target)
                and existing['priority'] < priority and not existing['prepare']
                and existing['public']['status'] not in TERMINAL for existing in self.jobs.values()
            ):
                raise RuntimeError('safety_voice_active')
            # Pending/running duplicate and a short completed-job cooldown are
            # scoped to the same event, never delaying the first alarm.
            for existing in reversed(list(self.jobs.values())):
                if (existing['scope'] == scope and existing['event'] == event and existing['prepare'] == prepare
                    and not existing['cancel'].is_set()
                    and (existing['public']['status'] not in TERMINAL or now-existing['created'] < 2)):
                    if on_complete and existing['public']['status'] not in TERMINAL:
                        existing['callbacks'].append(on_complete)
                    return dict(self._public(existing), deduplicated=True)
            if not prepare:
                for existing in self.jobs.values():
                    if (existing['priority'] > priority and existing['target_key'] == self._target_key(elevator, target)
                            and (not simulated or (existing['public']['simulated'] and existing['scope'] == scope))
                            and existing['public']['status'] not in TERMINAL):
                        existing['cancel'].set()
                        existing['public']['preempted_by_event'] = event
            # Urgent jobs replace lower-priority pending jobs when saturated.
            waiting = [j for j in self.jobs.values() if j['public']['status'] == 'queued']
            if len(waiting) >= self.max_pending:
                worst = max(waiting, key=lambda j:j['priority'])
                if worst['priority'] <= priority:
                    raise RuntimeError('voice_queue_full')
                worst['cancel'].set()
                worst['public']['status'] = 'cancelled'
                worst['public'].update(status_reason='cancelled', delivery_outcome='cancelled')
            public = dict(id=uuid.uuid4().hex, event=event, preset_key=preset, status='queued',
                simulated=simulated, target=target, device_id=identifier, prepare=prepare, text=text,
                created_at=time.time(), queue_ms=None, render_ms=None, delivery_ms=None,
                total_ms=None, cache_hit=False, accepted=False, audible_confirmed=None,
                playback_complete=None, playback_quality=None, feedback_note='',
                first_audio_ms=None, timing_note='设备实际出声需人工确认，发送完成耗时不等于首声延迟')
            public.update(transport=None, status_reason='queued', delivery_outcome=None)
            public['upload_started_ms'] = None
            job = dict(public=public, event=event, scope=scope, priority=priority, created=now,
                deadline=now+(120 if prepare else 15),
                start_deadline=now+3 if event == 'smoking' and not prepare else None,
                cancel=threading.Event(), elevator=deepcopy(elevator),
                prepare=prepare, target_key=self._target_key(elevator, target), callbacks=[on_complete] if on_complete else [])
            self.jobs[public['id']] = job
            if len(self.pending) > self.max_pending*4:
                self.pending = [item for item in self.pending if self.jobs.get(item[2], {}).get('public', {}).get('status') == 'queued']
                heapq.heapify(self.pending)
            while len(self.jobs) > 256:
                removable = next((key for key, value in self.jobs.items() if value['public']['status'] in TERMINAL), None)
                if removable is None:
                    break
                self.jobs.pop(removable)
            heapq.heappush(self.pending, (priority, now, public['id']))
            self.condition.notify_all()
            return self._public(job)

    def _target_key(self, elevator, target):
        if target == 'local_speaker':
            return 'local_speaker'
        # Two device records for one physical endpoint must not open sessions
        # concurrently. Never expose the endpoint or credentials in job output.
        connection = parse_rtsp_connection(getattr(elevator, 'rtsp_url', ''), getattr(elevator, 'camera_ip', ''))
        return hashlib.sha256(connection.host.lower().encode()).hexdigest()

    def _public(self, job):
        with self.condition:
            return deepcopy(job['public'])

    def get(self, identifier):
        with self.condition:
            return self._public(self.jobs[identifier])

    def cancel(self, scope):
        callbacks = []
        with self.condition:
            count = 0
            for job in self.jobs.values():
                if job['scope'] == scope and job['public']['status'] not in TERMINAL:
                    job['cancel'].set()
                    if job['public']['status'] == 'queued':
                        job['public']['status'] = 'cancelled'
                        job['public'].update(status_reason='cancelled', delivery_outcome='cancelled')
                        job['public']['total_ms'] = round((time.monotonic()-job['created'])*1000, 2)
                        callbacks.extend((callback, self._public(job)) for callback in job['callbacks'])
                    count += 1
            self.condition.notify_all()
        for callback, result in callbacks:
            try: callback(result)
            except Exception: pass
        return count

    def stop(self):
        with self.condition:
            self.closed = True
            for job in self.jobs.values():
                job['cancel'].set()
                if job['public']['status'] == 'queued':
                    job['public']['status'] = 'cancelled'
                    job['public'].update(status_reason='cancelled', delivery_outcome='cancelled')
            self.condition.notify_all()
        # Do not freeze the API/event loop while an OS/network operation exits.

    def _take(self, urgent_only=False):
        deferred = []
        selected = None
        while self.pending:
            item = heapq.heappop(self.pending)
            job = self.jobs.get(item[2])
            if job is None or job['public']['status'] != 'queued':
                continue
            if urgent_only and (job['public']['simulated'] or job['prepare'] or job['event'] == 'smoking'):
                deferred.append(item)
                continue
            if job['target_key'] in self.busy_targets:
                deferred.append(item)
                continue
            self.busy_targets.add(job['target_key'])
            selected = job
            break
        for item in deferred:
            heapq.heappush(self.pending, item)
        return selected

    def _worker(self, urgent_only=False):
        while True:
            with self.condition:
                if self.closed:
                    return
                job = self._take(urgent_only)
                if job is None:
                    self.condition.wait(.1)
                    continue
                job['public'].update(status='preparing' if job['prepare'] else 'rendering',
                    queue_ms=round((time.monotonic()-job['created'])*1000, 2))
            self._execute(job)
            with self.condition:
                self.busy_targets.discard(job['target_key'])
                self.condition.notify_all()
            for callback in job['callbacks']:
                try:
                    callback(self._public(job))
                except Exception:
                    pass

    def _execute(self, job):
        public = self._public(job)
        cancel, deadline = job['cancel'], job['deadline']
        delivery_started = None
        def publish():
            with self.condition:
                job['public'].update(public)
        def uploading():
            if public['upload_started_ms'] is None:
                public['upload_started_ms'] = round((time.monotonic()-job['created'])*1000, 2)
                publish()
        def transport_progress(values):
            # A custom adapter must not leak device addresses, response bodies
            # or exceptions into API exports. Persist observations immediately.
            public['transport'] = {**(public.get('transport') or {}), **public_transport(values)}
            publish()
        try:
            check_active(cancel, deadline)
            start_deadline = job.get('start_deadline')
            if start_deadline is not None:
                check_active(cancel, start_deadline)
            if not self.service.enabled:
                raise RuntimeError('voice_disabled')
            capability = None
            if public['target'] == 'camera_speaker' and not job['prepare']:
                capability = self.service.describe_delivery_capability(job['elevator'])
                if not capability.get('camera_delivery_supported'):
                    raise RuntimeError('camera_delivery_blocked')
            started = time.monotonic()
            asset, hit = self.assets.get(public['text'], public['preset_key'], cancel,
                                         min(deadline, start_deadline) if start_deadline is not None else deadline)
            public.update(render_ms=round((time.monotonic()-started)*1000, 2), cache_hit=hit)
            publish()
            if job['prepare']:
                public.update(status='ready', accepted=True)
                return
            check_active(cancel, deadline)
            if start_deadline is not None:
                check_active(cancel, start_deadline)
            if capability:
                try:
                    with wave.open(io.BytesIO(asset[0]), 'rb') as audio:
                        duration = audio.getnframes()/audio.getframerate()
                    if not 0 < duration <= 45:
                        raise ValueError('unsupported_audio_duration')
                except Exception as exc:
                    raise ValueError('invalid_audio_asset') from exc
                # The 15s original deadline limits waiting/preparation. Allow
                # actual playback its own bounded duration after that succeeds.
                deadline = time.monotonic()+min(60, duration+8)
                public['audio_duration_ms'] = round(duration*1000, 2)
                public['delivery_budget_ms'] = round(min(60, duration+8)*1000, 2)
            # Stage timings are updated while the HTTP request is still in
            # progress, so a slow camera doesn't hide where the delay occurs.
            public['status'] = 'sending' if capability else 'playing'
            publish()
            started = time.monotonic()
            with tempfile.TemporaryDirectory(prefix='voice-dispatch-') as folder:
                path = Path(folder)/('speech'+asset[1])
                path.write_bytes(asset[0])
                check_active(cancel, deadline)
                if capability:
                    adapter = self.service._adapter_registry.get(capability['camera_adapter_key'])
                    delivery_started = time.monotonic()
                    public['transport_job_offset_ms'] = round((delivery_started-job['created'])*1000, 2)
                    result = adapter.deliver(TalkbackRequest(
                        connection=parse_rtsp_connection(getattr(job['elevator'], 'rtsp_url', ''),
                            getattr(job['elevator'], 'camera_ip', ''), getattr(job['elevator'], 'camera_port', 554)),
                        audio_path=path, preset_key=public['preset_key'], text=public['text'],
                        timeout_seconds=3, cancel_event=cancel, deadline_monotonic=deadline,
                        timing_callback=uploading,
                        progress_callback=transport_progress,
                        vendor=capability.get('camera_vendor', '')))
                    result = result.to_dict() if hasattr(result, 'to_dict') else result
                    # Raw vendor exceptions may contain credentials/URLs. Only
                    # expose bounded status codes and numeric details.
                    public['device_status'] = result.get('status') if result.get('status') in {
                        'delivered', 'delivery_failed', 'cancelled', 'expired', 'unconfirmed'} else 'delivery_failed'
                    public['accepted'] = bool(result.get('accepted'))
                    details = result.get('details') or {}
                    public['response_uncertain'] = bool(details.get('response_uncertain')
                        or details.get('response_timeout_assumed_success') or result.get('status') == 'unconfirmed')
                    public['transport'] = {**(public.get('transport') or {}), **public_transport(details)}
                    public['status'] = 'sent' if public['accepted'] else 'failed'
                    if public['response_uncertain']:
                        public.update(status='unconfirmed', accepted=False)
                    elif public['device_status'] in {'cancelled', 'expired'}:
                        public.update(status=public['device_status'], accepted=False)
                    public['status_reason'] = public['transport'].get('reason_code') or {
                        'sent': 'device_acknowledged', 'unconfirmed': 'device_response_unconfirmed',
                        'expired': 'deadline_before_upload', 'cancelled': 'cancelled',
                        'failed': 'device_delivery_failed'}[public['status']]
                else:
                    public['accepted'] = bool(self.service.play_prepared_audio(path, cancel))
                    public['status'] = 'played' if public['accepted'] else 'failed'
            public['delivery_ms'] = round((time.monotonic()-started)*1000, 2)
            if cancel.is_set():
                public['status'] = 'cancelled'
                public['accepted'] = False
                public['stop_note'] = '已取消后续任务；设备或系统已接收的声音可能无法立即停止'
                public['status_reason'] = 'cancelled'
        except InterruptedError:
            public['status'] = 'cancelled'
            public['status_reason'] = 'cancelled'
        except TimeoutError:
            public['status'] = interrupted_outcome(public.get('transport') or {}, timeout=True)
            public['status_reason'] = ('deadline_after_audio_started' if public['status'] == 'unconfirmed'
                                       else 'deadline_before_upload')
            public['response_uncertain'] = public['status'] == 'unconfirmed'
        except Exception as exc:
            status = interrupted_outcome(public.get('transport') or {})
            public.update(status=status, status_reason='transport_failed', response_uncertain=status == 'unconfirmed', error_code=str(exc) if str(exc) in {
                'voice_disabled', 'camera_delivery_blocked', 'invalid_audio_asset'} else 'voice_delivery_failed')
        finally:
            if delivery_started is not None and public['delivery_ms'] is None:
                public['delivery_ms'] = round((time.monotonic()-delivery_started)*1000, 2)
            if public['status'] in TERMINAL:
                public['delivery_outcome'] = public['status']
                if public['status_reason'] == 'queued':
                    public['status_reason'] = {'ready':'audio_prepared','played':'local_playback_finished'}.get(public['status'],public['status'])
            public['total_ms'] = round((time.monotonic()-job['created'])*1000, 2)
            publish()
