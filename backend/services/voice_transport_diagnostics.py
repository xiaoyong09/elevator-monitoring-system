"""Bounded numeric/enum-only observations; never include URLs, bodies or secrets."""
from copy import deepcopy
import math
import time


TRANSPORT_FIELDS = {
    'schema_version', 'clock', 'stage', 'last_update_ms', 'outcome', 'reason_code',
    'codec', 'sample_rate_hz', 'audio_duration_seconds', 'packet_ms', 'paced_upload',
    'channel_open_started_ms', 'channel_opened_ms', 'channel_opened',
    'audio_attempts', 'payload_bytes', 'bytes_offered', 'total_bytes_offered',
    'upload_started_ms', 'upload_completed_ms', 'upload_complete',
    'response_headers_ms', 'response_headers_received', 'http_status',
    'response_body_bytes', 'response_body_complete', 'response_completed_ms',
    'response_received', 'device_status_code', 'upload_response_ms', 'playback_hold_seconds',
    'close_started_ms', 'close_completed_ms', 'close_succeeded', 'close_http_status',
    'interrupted_stage', 'transport_error', 'audio_submission_started',
    'channel_query_http_status', 'channel_open_http_status',
}
STAGES = {'preparing_payload', 'checking_channel', 'opening_channel', 'channel_open',
          'uploading', 'waiting_response_headers', 'reading_response_body', 'device_acknowledged'}
REASONS = {'completed', 'connection_incomplete', 'audio_payload_invalid', 'channel_unavailable',
           'unsupported_audio_codec', 'device_rejected', 'response_headers_timeout',
           'response_body_timeout', 'upload_timeout', 'connection_failed', 'connection_timeout',
           'protocol_error', 'response_too_large', 'deadline_before_upload',
           'deadline_after_audio_started', 'cancelled', 'transport_failed', 'response_incomplete'}


def public_transport(values):
    """Allowlist adapter observations before placing them in job/API exports."""
    result = {}
    enums = {'clock': {'delivery_start'}, 'stage': STAGES, 'interrupted_stage': STAGES,
             'outcome': {'sent', 'unconfirmed', 'failed', 'cancelled', 'expired'},
             'reason_code': REASONS, 'transport_error': REASONS,
             'codec': {'alaw', 'ulaw', 'pcm16le'}}
    for key, value in (values or {}).items():
        if key not in TRANSPORT_FIELDS:
            continue
        if key in enums:
            if isinstance(value, str) and value in enums[key]: result[key] = value
        elif isinstance(value, bool):
            result[key] = value
        elif isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 1e12:
            result[key] = value
    return result


class TransportDiagnostics:
    def __init__(self, callback=None):
        self.started = time.monotonic()
        self.callback = callback
        self.last_publish = -math.inf
        self.data = dict(schema_version=1, clock='delivery_start', stage='preparing_payload',
            channel_opened=False, audio_submission_started=False, upload_complete=False,
            bytes_offered=0, total_bytes_offered=0, response_headers_received=False,
            response_body_complete=False, response_body_bytes=0, close_succeeded=False)

    def ms(self): return round((time.monotonic()-self.started)*1000, 2)

    def update(self, *, force=True, **values):
        self.data.update(public_transport(values))
        self.data['last_update_ms'] = self.ms()
        if force or time.monotonic()-self.last_publish >= .2:
            self.last_publish = time.monotonic()
            if callable(self.callback):
                try: self.callback(self.snapshot())
                except Exception: pass

    def snapshot(self): return deepcopy(self.data)

    def begin_audio_attempt(self):
        for key in ('http_status', 'response_headers_ms', 'response_completed_ms',
                    'upload_completed_ms', 'transport_error', 'interrupted_stage'):
            self.data.pop(key, None)
        self.update(audio_attempts=self.data.get('audio_attempts', 0)+1,
            response_headers_received=False, response_body_complete=False,
            response_body_bytes=0, response_received=False, upload_complete=False, bytes_offered=0)

    def interrupted(self, reason):
        self.update(interrupted_stage=self.data['stage'], transport_error=reason)

    def result(self, outcome, reason):
        self.update(outcome=outcome, reason_code=reason)
        return self.snapshot()


def interrupted_outcome(values, *, cancelled=False, timeout=False):
    """Submitting bytes is evidence of uncertainty, never evidence of playback."""
    if cancelled: return 'cancelled'
    if values.get('audio_submission_started') or values.get('bytes_offered', 0) > 0:
        return 'unconfirmed'
    return 'expired' if timeout else 'failed'
