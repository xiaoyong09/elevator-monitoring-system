"""Bounded optional observation pipeline, independent of alarms and work orders."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
import json
import multiprocessing
from pathlib import Path
import queue
import sqlite3
import threading
import time
import uuid

import cv2

from ..core.smoking_detector import SmokingConsensus, SmokingSettings, smoking_worker


class SmokingService:
    def __init__(self, elevator_service, *, worker_target=smoking_worker):
        self.elevators = elevator_service
        self.root = Path(elevator_service.db.db_path).resolve().parent / 'smoking'
        self.db_path = self.root / 'observations.sqlite3'
        self.lock = threading.RLock()
        self.settings = {}
        self.generations = {}
        self.states = {}
        self.consensus = {}
        self.pending = OrderedDict()
        self.voice_results = queue.Queue(maxsize=64)
        self.last_offer = {}
        self.retry_after = {}
        self.cancelled_devices = set()
        self.wake = threading.Event()
        self.stop_event = threading.Event()
        self.thread = None
        self.process = None
        self.incoming = self.outgoing = None
        self.worker_target = worker_target
        self.voice_getter = lambda: None
        self.last_prune = 0
        if self.db_path.exists():
            with self._db() as db:
                for identifier, raw in db.execute('SELECT device_id, settings FROM settings'):
                    try: self.settings[identifier] = SmokingSettings.model_validate_json(raw)
                    except ValueError: self.settings[identifier] = SmokingSettings()
                for identifier, created in db.execute('SELECT device_id, MAX(created) FROM events GROUP BY device_id'):
                    self.consensus[identifier] = SmokingConsensus(
                        last_event_monotonic=time.monotonic()-max(0, time.time()-created))

    @contextmanager
    def _db(self):
        self.root.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.db_path, timeout=2)
        db.execute('CREATE TABLE IF NOT EXISTS settings(device_id TEXT PRIMARY KEY, settings TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, device_id TEXT NOT NULL, created REAL NOT NULL, data TEXT NOT NULL)')
        db.execute('CREATE INDEX IF NOT EXISTS events_device ON events(device_id, created DESC)')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def configure(self, identifier, settings):
        elevator = self.elevators.get_elevator(identifier)
        if settings.mode != 'off' and not self.model_info(settings)['available']:
            raise ValueError('请先准备兼容的单类别YOLOv8/11 ONNX模型')
        if settings.mode == 'voice':
            voice = self.voice_getter()
            if not (voice and voice.enabled and elevator.has_audio
                    and voice.describe_delivery_capability(elevator).get('camera_delivery_supported')):
                raise ValueError('该设备播音链路不可用；请选择静默观察或先完善设备语音配置')
        with self.lock:
            with self._db() as db:
                db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (identifier, settings.model_dump_json()))
            self.settings[identifier] = settings
            self._invalidate(identifier, 'settings_changed')
            self.last_offer.pop(identifier, None)
            self.retry_after.pop(identifier, None)
        self._cancel_voice()
        if settings.mode != 'off':
            voice = self.voice_getter()
            if voice and voice.enabled:
                try:
                    voice.get_dispatcher().submit('smoking', elevator=elevator, target='camera_speaker',
                        scope=f'smoking-prewarm:{identifier}', prepare=True)
                except (ValueError, RuntimeError): pass
        return self.status(identifier)

    def model_info(self, settings):
        path = settings.resolved_model()
        available = path.is_file() and path.suffix.lower() == '.onnx' and 0 < path.stat().st_size <= 64*1024*1024
        return dict(available=available, name=path.name, format='single_class_yolo_v8_11_onnx',
                    field_accuracy_verified=False, electronic_cigarette_verified=False)

    def status(self, identifier):
        with self.lock:
            settings = self.settings.get(identifier, SmokingSettings())
            result = dict(settings=settings.model_dump(), model=self.model_info(settings),
                runtime=deepcopy(self.states.get(identifier, dict(state='off' if settings.mode == 'off' else 'waiting_for_person'))),
                process_isolated=True, max_parallel_inferences=1, max_people_per_frame=3,
                max_pending_cameras=8, retention_days=7, max_records=500,
                creates_safety_alarm=False, creates_work_order=False,
                actual_audio_requires_confirmation=True)
        return result

    def _invalidate(self, identifier, reason):
        self.generations[identifier] = self.generations.get(identifier, 0)+1
        self.pending.pop(identifier, None)
        if identifier in self.consensus:
            self.consensus[identifier].reset()
        self.states[identifier] = dict(state=reason)
        self.cancelled_devices.add(identifier)
        self.wake.set()

    def invalidate(self, identifier, reason='monitor_stopped'):
        with self.lock:
            self._invalidate(identifier, reason)

    def offer(self, identifier, frame, stats):
        """Called on monitor thread: no model, DB, encoding, process start or voice I/O."""
        settings = self.settings.get(identifier)
        if not settings or settings.mode == 'off' or self.stop_event.is_set():
            return
        now = time.monotonic()
        if now < self.retry_after.get(identifier, 0):
            return
        if now-self.last_offer.get(identifier, -1e9) < settings.interval_seconds:
            return
        self.last_offer[identifier] = now
        state, scene = stats.get('state') or {}, stats.get('scene_health') or {}
        sample = stats.get('sample') or {}
        ai = (stats.get('occupancy') or {}).get('ai') or {}
        try:
            source_time = datetime.fromisoformat(sample['captured_at']).timestamp()
            # ISO timestamps round to microseconds; tolerate only sub-tick skew.
            valid = (-.05 <= time.time()-source_time <= 2 and frame is not None
                and frame.shape[1] >= 640 and frame.shape[0] >= 360
                and frame.shape[1]*frame.shape[0] <= 1920*1080
                and scene.get('level') == 'healthy' and ai.get('status') == 'inferred'
                and -.05 <= time.time()-float(ai.get('submitted_at', 0)) <= 1.5
                and str(state.get('state', '')).upper() != 'ALARM'
                and float((stats.get('pipeline_timing') or {}).get('process_frame_ms', 0)) < 250)
        except (ValueError, TypeError, KeyError):
            valid = False
        people = []
        if valid:
            roi = ai.get('roi') or {}
            for person in ai.get('detections') or []:
                if (person.get('label') != 'person' or not person.get('track_confirmed')
                        or person.get('track_id') is None or float(person.get('confidence', 0)) < .55):
                    continue
                box = person['box']
                x, y = int(box['x'])+int(roi.get('x', 0)), int(box['y'])+int(roi.get('y', 0))
                w, h = int(box['width']), int(box['height'])
                if x >= 0 and y >= 0 and w >= 40 and h >= 120 and x+w <= frame.shape[1] and y+h <= frame.shape[0]:
                    people.append(dict(track_id=person['track_id'], box=dict(x=x, y=y, width=w, height=h)))
        if not self.lock.acquire(blocking=False):
            return
        try:
            if not valid or not people:
                reason = 'waiting_for_fresh_clear_person'
                if frame is not None and (frame.shape[1] < 640 or frame.shape[0] < 360):
                    reason = 'source_resolution_insufficient'
                if frame is not None and frame.shape[1]*frame.shape[0] > 1920*1080:
                    reason = 'source_resolution_exceeds_budget'
                if str(state.get('state')).upper() == 'ALARM': reason = 'yielding_to_safety_alarm'
                self._invalidate(identifier, reason)
                return
            if identifier not in self.pending and len(self.pending) >= 8:
                self.states[identifier] = dict(state='capacity_limited')
                return
            # At most 8 native 1080P frames pending and one in flight; no second RTSP session.
            self.pending[identifier] = dict(device_id=identifier, generation=self.generations.get(identifier, 0),
                source_time=source_time, sample=deepcopy(sample), frame=frame.copy(), people=people[:3],
                ai_source_time=ai.get('submitted_at'), model_path=str(settings.resolved_model()), confidence=settings.confidence)
            if self.thread is None:
                self.thread = threading.Thread(target=self._loop, daemon=True, name='smoking-controller')
                self.thread.start()
            self.wake.set()
        finally:
            self.lock.release()

    def _start_process(self):
        context = multiprocessing.get_context('spawn')
        self.incoming, self.outgoing = context.Queue(maxsize=1), context.Queue(maxsize=1)
        self.process = context.Process(target=self.worker_target, args=(self.incoming, self.outgoing),
                                       name='smoking-inference', daemon=True)
        self.process.start()

    def _stop_process(self):
        if self.process:
            if self.process.is_alive(): self.process.terminate()
            self.process.join(timeout=1)
        for channel in (self.incoming, self.outgoing):
            if channel:
                channel.cancel_join_thread(); channel.close()
        self.process = self.incoming = self.outgoing = None

    def _cancel_voice(self):
        with self.lock:
            identifiers = list(self.cancelled_devices); self.cancelled_devices.clear()
        voice = self.voice_getter()
        if voice and getattr(voice, '_dispatcher', None):
            for identifier in identifiers:
                voice._dispatcher.cancel(f'smoking:{identifier}')

    def _loop(self):
        try:
            while not self.stop_event.is_set():
                self._cancel_voice()
                self._drain_voice_results()
                with self.lock:
                    job = self.pending.popitem(last=False)[1] if self.pending else None
                if job is None:
                    self.wake.wait(.2); self.wake.clear(); continue
                if time.time()-job['source_time'] > 2:
                    continue
                try:
                    if not self.process or not self.process.is_alive(): self._start_process()
                    model_stat = Path(job['model_path']).stat()
                    job['model_revision'] = (model_stat.st_mtime_ns, model_stat.st_size)
                    self.incoming.put_nowait(job)
                    deadline = time.monotonic()+12
                    while not self.stop_event.is_set():
                        self._cancel_voice()
                        try: result = self.outgoing.get(timeout=.1); break
                        except queue.Empty:
                            if not self.process.is_alive() or time.monotonic() > deadline:
                                raise TimeoutError('smoking_worker_timeout')
                    else: break
                    self._accept(job, result)
                except Exception:
                    self._stop_process()
                    with self.lock:
                        if job['device_id'] in self.consensus:
                            self.consensus[job['device_id']].reset()
                        self.states[job['device_id']] = dict(state='model_or_worker_unavailable')
                        self.retry_after[job['device_id']] = time.monotonic()+30
                    self.stop_event.wait(1)
        finally:
            self._stop_process()

    def _accept(self, job, result):
        identifier = job['device_id']
        with self.lock:
            settings = self.settings.get(identifier, SmokingSettings())
            if (settings.mode == 'off' or job['generation'] != self.generations.get(identifier, 0)
                    or time.time()-job['source_time'] > 3 or self.stop_event.is_set()):
                return
            if result.get('error'):
                if identifier in self.consensus:
                    self.consensus[identifier].reset()
                self.retry_after[identifier] = time.monotonic()+30
                self.states[identifier] = dict(state=result['error']); return
            elevator = self.elevators.get_elevator(identifier)
            if elevator is None:
                return
            masks = [r for r in elevator.rois if r.type == 'mask']
            detections = [d for d in result['detections'] if not any(
                r.x <= d['box']['x']+d['box']['width']/2 <= r.x+r.width
                and r.y <= d['box']['y']+d['box']['height']/2 <= r.y+r.height for r in masks)]
            consensus = self.consensus.setdefault(identifier, SmokingConsensus())
            event = consensus.observe(job['source_time'], detections, settings)
            self.states[identifier] = dict(state='candidate' if detections else 'observing',
                last_sample=job['sample'], last_inference_ms=result.get('inference_ms'), candidate_count=len(detections))
            if event is None:
                return
            event.update(id=uuid.uuid4().hex, device_id=identifier, mode=settings.mode,
                occurred_at=datetime.fromtimestamp(job['source_time']).isoformat(), recorded_at=datetime.now().isoformat(),
                sample=job['sample'], people=job['people'], ai_source_time=job['ai_source_time'],
                inference_ms=result.get('inference_ms'), source_to_confirmation_ms=round((time.time()-job['source_time'])*1000, 2),
                model_sha256=result.get('model_sha256'),
                feedback='unreviewed', voice=dict(status='silent_observation'))
            # Speech submission precedes disk encoding/writes. Scope, expiry and
            # lower priority prevent old smoking reminders delaying safety voice.
            if settings.mode == 'voice':
                voice = self.voice_getter()
                try:
                    event['voice'] = voice.get_dispatcher().submit('smoking', elevator=elevator,
                        scope=f'smoking:{identifier}', on_complete=lambda output: self._queue_voice_result(event['id'], output))
                except Exception:
                    event['voice'] = dict(status='unavailable')
            self.states[identifier].update(last_event_id=event['id'], state='confirmed_suspected_smoking')
        try:
            self._save_event(job['frame'], event)
        except (OSError, sqlite3.Error):
            with self.lock:
                self.states[identifier] = dict(state='observation_storage_unavailable')

    def _save_event(self, frame, event):
        self.root.mkdir(parents=True, exist_ok=True)
        okay, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        event['image_available'] = bool(okay)
        if okay: (self.root / (event['id']+'.jpg')).write_bytes(encoded.tobytes())
        try:
            with self.lock, self._db() as db:
                db.execute('INSERT INTO events VALUES (?,?,?,?)',
                    (event['id'], event['device_id'], time.time(), json.dumps(event, ensure_ascii=False)))
                job_id = event['voice'].get('id')
                voice = self.voice_getter()
                if job_id and voice and getattr(voice, '_dispatcher', None):
                    try:
                        current = voice._dispatcher.get(job_id)
                        db.execute('UPDATE events SET data=? WHERE id=?',
                            (json.dumps({**event, 'voice': current}, ensure_ascii=False), event['id']))
                    except KeyError: pass
        except Exception:
            (self.root / (event['id']+'.jpg')).unlink(missing_ok=True)
            raise
        self._prune()

    def _save_voice(self, identifier, output):
        # The first very fast completion can precede event insertion; the event
        # status API also refreshes from dispatcher's job to cover that race.
        with self.lock:
            with self._db() as db:
                row = db.execute('SELECT data FROM events WHERE id=?', (identifier,)).fetchone()
                if row:
                    event = json.loads(row[0]); event['voice'] = output
                    db.execute('UPDATE events SET data=? WHERE id=?', (json.dumps(event, ensure_ascii=False), identifier))

    def _queue_voice_result(self, identifier, output):
        # Voice workers must never wait for observation storage or its locks.
        try: self.voice_results.put_nowait((identifier, output))
        except queue.Full: pass
        self.wake.set()

    def _drain_voice_results(self):
        for _ in range(16):
            try: identifier, output = self.voice_results.get_nowait()
            except queue.Empty: break
            try: self._save_voice(identifier, output)
            except (OSError, sqlite3.Error): pass

    def _prune(self):
        with self.lock, self._db() as db:
            rows = db.execute('SELECT id, created FROM events ORDER BY created DESC').fetchall()
            kept_bytes = 0
            for index, (identifier, created) in enumerate(rows):
                path = self.root / (identifier+'.jpg')
                kept_bytes += path.stat().st_size if path.exists() else 0
                if index >= 500 or created < time.time()-7*86400 or kept_bytes > 100*1024*1024:
                    path.unlink(missing_ok=True); db.execute('DELETE FROM events WHERE id=?', (identifier,))

    def events(self, identifier, limit=30):
        if not self.db_path.exists(): return []
        with self.lock, self._db() as db:
            self._prune()
            rows = db.execute('SELECT data FROM events WHERE device_id=? ORDER BY created DESC LIMIT ?', (identifier, limit)).fetchall()
        events = [json.loads(row[0]) for row in rows]
        voice = self.voice_getter()
        for event in events:
            job_id = event.get('voice', {}).get('id')
            if job_id and voice and getattr(voice, '_dispatcher', None):
                try: event['voice'] = voice._dispatcher.get(job_id)
                except KeyError: pass
        return events

    def feedback(self, identifier, event_id, verdict, note):
        with self.lock, self._db() as db:
            row = db.execute('SELECT data FROM events WHERE id=? AND device_id=?', (event_id, identifier)).fetchone()
            if not row: raise KeyError(event_id)
            event = json.loads(row[0]); event.update(feedback=verdict, feedback_note=note, reviewed_at=datetime.now().isoformat())
            db.execute('UPDATE events SET data=? WHERE id=?', (json.dumps(event, ensure_ascii=False), event_id))
            return event

    def image_path(self, identifier, event_id):
        if not self.db_path.exists(): return None
        with self._db() as db:
            row = db.execute('SELECT id FROM events WHERE id=? AND device_id=?', (event_id, identifier)).fetchone()
        path = self.root / (event_id+'.jpg')
        return path if row and path.exists() else None

    def close(self):
        self.stop_event.set(); self.wake.set()
        with self.lock:
            self.pending.clear()
            self.cancelled_devices.update(self.settings)
        self._cancel_voice()
        if self.thread: self.thread.join(timeout=3)
