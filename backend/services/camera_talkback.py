"""
Camera talkback adapters.

Provides a small abstraction for vendor-specific camera-side audio delivery.
"""

from __future__ import annotations

import audioop
import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
import time
import threading
import hashlib
import json
from typing import Dict, Iterable, Optional
from urllib.parse import unquote, urlparse
import wave
import xml.etree.ElementTree as ET

import httpx
from .voice_transport_diagnostics import TransportDiagnostics, interrupted_outcome


@dataclass
class CameraConnectionInfo:
    host: str
    username: str = ""
    password: str = ""
    rtsp_url: str = ""
    camera_ip: str = ""
    candidate_http_ports: list[Optional[int]] = field(default_factory=list)


@dataclass
class TalkbackRequest:
    connection: CameraConnectionInfo
    audio_path: Path
    preset_key: str
    text: str
    timeout_seconds: float = 8.0
    vendor: str = ""
    cancel_event: object = None
    deadline_monotonic: Optional[float] = None
    timing_callback: object = None
    progress_callback: object = None
    transport_trace: object = field(default=None, repr=False, compare=False)


class _ControlledClient:
    """Bound every new camera request by job deadline and cancellation."""
    def __init__(self, client, request):
        self.client, self.control = client, request

    def request(self, method, url, **kwargs):
        if self.control.cancel_event and self.control.cancel_event.is_set():
            raise InterruptedError('voice_cancelled')
        remaining = self.control.deadline_monotonic-time.monotonic()
        if remaining <= 0:
            raise TimeoutError('voice_expired')
        supplied = kwargs.get('timeout', httpx.Timeout(self.control.timeout_seconds))
        supplied = supplied if isinstance(supplied, httpx.Timeout) else httpx.Timeout(supplied)
        kwargs['timeout'] = httpx.Timeout(**{key: min(remaining, value) if value is not None else remaining
            for key, value in supplied.as_dict().items()})
        return self.client.request(method, url, **kwargs)

    def get(self, url, **kwargs):
        return self.request('GET', url, **kwargs)

    def put(self, url, **kwargs):
        return self.request('PUT', url, **kwargs)


class _CancellableHTTPClient:
    """Use async socket cancellation behind the synchronous adapter contract.

    Cancelling a task releases the upload/response socket before the worker
    starts another job. No detached request threads or overlapping audio sends.
    """
    def __init__(self, request, **kwargs):
        self.control = request
        self.loop = asyncio.new_event_loop()
        self.client = httpx.AsyncClient(**kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        try: self.loop.run_until_complete(self.client.aclose())
        finally: self.loop.close()

    def request(self, method, url, **kwargs):
        cleanup = bool(kwargs.pop('_cleanup', False))
        audio_request = '/audiodata' in url.lower()
        trace = self.control.transport_trace
        if isinstance(kwargs.get('content'), _PacedAudio):
            audio = kwargs['content']
            class AsyncBody:
                def __aiter__(self): return audio.__aiter__()
            kwargs['content'] = AsyncBody()
        async def execute():
            async def exchange():
                # Observe headers separately: a 200 with an unfinished body is
                # not the same failure as receiving no HTTP response at all.
                outgoing = self.client.build_request(method, url, **kwargs)
                response = await self.client.send(outgoing, stream=True)
                try:
                    if audio_request and trace:
                        trace.update(stage='reading_response_body', response_headers_received=True,
                            response_headers_ms=trace.ms(), http_status=response.status_code)
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body)+len(chunk) > 65536:
                            raise ValueError('response_too_large')
                        body.extend(chunk)
                        if audio_request and trace:
                            trace.update(force=False, response_body_bytes=len(body))
                    if audio_request and trace:
                        trace.update(response_body_complete=True, response_body_bytes=len(body),
                            response_completed_ms=trace.ms(), response_received=True)
                    # Preserve the httpx Response API used by capability/open
                    # parsing, but never export its raw body through diagnostics.
                    response._content = bytes(body)
                    return response
                finally:
                    await response.aclose()
            task = asyncio.create_task(exchange())
            try:
                while not task.done():
                    if not cleanup:
                        if self.control.cancel_event and self.control.cancel_event.is_set():
                            raise InterruptedError('voice_cancelled')
                        if (self.control.deadline_monotonic is not None
                                and time.monotonic() >= self.control.deadline_monotonic):
                            raise TimeoutError('voice_expired')
                    await asyncio.wait({task}, timeout=.025)
                return await task
            finally:
                if not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError): await task
        return self.loop.run_until_complete(execute())

    def get(self, url, **kwargs): return self.request('GET', url, **kwargs)
    def put(self, url, **kwargs): return self.request('PUT', url, **kwargs)


class _PacedAudio:
    """Replayable for DigestAuth; native 40ms packets avoid camera buffer bursts."""
    def __init__(self, payload, bytes_per_second, control=None, trace=None):
        self.payload, self.rate, self.control = payload, bytes_per_second, control
        self.trace = trace
        self.chunk_bytes = max(1, int(bytes_per_second*.04))

    def _active(self):
        if self.control and self.control.cancel_event and self.control.cancel_event.is_set():
            raise InterruptedError('voice_cancelled')
        if (self.control and self.control.deadline_monotonic is not None
                and time.monotonic() >= self.control.deadline_monotonic):
            raise TimeoutError('voice_expired')

    def __iter__(self):
        started = time.monotonic()
        self._begin()
        for offset in range(0, len(self.payload), self.chunk_bytes):
            while time.monotonic() < started+offset/self.rate:
                self._active(); time.sleep(min(.02, max(0, started+offset/self.rate-time.monotonic())))
            self._active()
            self._offering(offset)
            yield self.payload[offset:offset+self.chunk_bytes]
        self._complete()

    async def __aiter__(self):
        started = time.monotonic()
        self._begin()
        for offset in range(0, len(self.payload), self.chunk_bytes):
            while time.monotonic() < started+offset/self.rate:
                self._active(); await asyncio.sleep(min(.02, max(0, started+offset/self.rate-time.monotonic())))
            self._active()
            self._offering(offset)
            yield self.payload[offset:offset+self.chunk_bytes]
        self._complete()

    def _begin(self):
        if self.trace:
            self.trace.update(stage='uploading', upload_complete=False, bytes_offered=0)

    def _offering(self, offset):
        if offset == 0 and self.control and callable(self.control.timing_callback):
            self.control.timing_callback()
        if self.trace:
            size = len(self.payload[offset:offset+self.chunk_bytes])
            values = dict(audio_submission_started=True, bytes_offered=offset+size,
                          total_bytes_offered=self.trace.data['total_bytes_offered']+size)
            if not self.trace.data.get('upload_started_ms'):
                values['upload_started_ms'] = self.trace.ms()
            # Offered to the HTTP body iterator, not confirmed by the device.
            self.trace.update(force=offset == 0, **values)

    def _complete(self):
        if self.trace:
            self.trace.update(stage='waiting_response_headers', upload_complete=True,
                              upload_completed_ms=self.trace.ms())


@dataclass
class TalkbackResult:
    accepted: bool
    status: str
    message: str
    delivery_backend: str
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "accepted": self.accepted,
            "status": self.status,
            "message": self.message,
            "delivery_backend": self.delivery_backend,
            "details": dict(self.details),
        }


def parse_rtsp_connection(rtsp_url: str, camera_ip: str = "", camera_port: int = 554) -> CameraConnectionInfo:
    parsed = urlparse(rtsp_url)
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    host = parsed.hostname or camera_ip or ""
    candidate_http_ports: list[Optional[int]] = []

    if parsed.port and parsed.port != 554:
        candidate_http_ports.append(parsed.port)
    if camera_port and camera_port not in (0, 554):
        candidate_http_ports.append(camera_port)

    candidate_http_ports.extend([None, 80, 8000, 443])
    normalized_ports: list[Optional[int]] = []
    for item in candidate_http_ports:
        if item not in normalized_ports:
            normalized_ports.append(item)

    return CameraConnectionInfo(
        host=host,
        username=username,
        password=password,
        rtsp_url=rtsp_url,
        camera_ip=camera_ip,
        candidate_http_ports=normalized_ports,
    )


class CameraTalkbackAdapter:
    key = ""

    def describe(self, elevator=None) -> Dict[str, object]:
        return {
            "supported": False,
            "status": "adapter_missing",
            "message": "adapter_missing",
            "missing_requirements": [],
            "suggested_actions": [],
        }

    def deliver(self, request: TalkbackRequest) -> TalkbackResult:
        raise NotImplementedError


class BlockedCameraTalkbackAdapter(CameraTalkbackAdapter):
    def __init__(
        self,
        *,
        key: str,
        status: str,
        message: str,
        missing_requirements: Optional[Iterable[str]] = None,
        suggested_actions: Optional[Iterable[str]] = None,
    ):
        self.key = key
        self._status = status
        self._message = message
        self._missing_requirements = list(missing_requirements or [])
        self._suggested_actions = list(suggested_actions or [])

    def describe(self, elevator=None) -> Dict[str, object]:
        return {
            "supported": False,
            "status": self._status,
            "message": self._message,
            "missing_requirements": list(self._missing_requirements),
            "suggested_actions": list(self._suggested_actions),
        }

    def deliver(self, request: TalkbackRequest) -> TalkbackResult:
        return TalkbackResult(
            accepted=False,
            status=self._status,
            message=self._message,
            delivery_backend=self.key,
            details={"blocked": True},
        )


class HikvisionISAPITalkbackAdapter(CameraTalkbackAdapter):
    key = "hikvision_isapi_talkback"
    _pcm_sample_rate = 8000
    _pcm_sample_width = 2
    _leading_silence_ms = 120
    _session_hold_padding_seconds = 0.6
    _session_hold_max_seconds = 60.0

    def __init__(self):
        self._route_cache = {}
        self._route_lock = threading.Lock()

    def describe(self, elevator=None) -> Dict[str, object]:
        return {
            "supported": True,
            "status": "ready",
            "message": "hikvision_camera_talkback_ready",
            "missing_requirements": [],
            "suggested_actions": [
                "保持摄像机启用双向语音、音频输入和扬声器外放。",
                "如首次外放失败，请核对摄像机账号权限和 Web 管理端口。",
            ],
        }

    def deliver(self, request: TalkbackRequest) -> TalkbackResult:
        trace = TransportDiagnostics(request.progress_callback)
        request.transport_trace = trace
        connection = request.connection

        def finish(status, reason):
            outcome = {'delivered': 'sent', 'delivery_failed': 'failed'}.get(status, status)
            details = trace.result(outcome, reason)
            if status == 'unconfirmed': details['response_uncertain'] = True
            return TalkbackResult(status == 'delivered', status, reason, self.key, details)

        if not connection.host or not connection.username or not connection.password:
            return finish('delivery_failed', 'connection_incomplete')
        try:
            payloads = self._build_candidate_payloads(request.audio_path)
        except Exception:
            return finish('delivery_failed', 'audio_payload_invalid')

        timeout = httpx.Timeout(request.timeout_seconds, connect=min(3.0, request.timeout_seconds))
        auth = httpx.DigestAuth(connection.username, connection.password)
        cache_key = hashlib.sha256(repr((connection.host, connection.username, connection.password,
                                        connection.candidate_http_ports)).encode()).hexdigest()
        with self._route_lock:
            cached = self._route_cache.get(cache_key)
        if cached and time.monotonic()-cached[2] > 300:
            cached = None
        try:
            factory = (lambda **kwargs: _CancellableHTTPClient(request, **kwargs)) if request.deadline_monotonic else httpx.Client
            with factory(auth=auth, timeout=timeout, verify=False, trust_env=False) as raw_client:
                client = _ControlledClient(raw_client, request) if request.deadline_monotonic else raw_client
                urls = self._candidate_base_urls(connection)
                if cached and cached[0] in urls:
                    urls.remove(cached[0]); urls.insert(0, cached[0])
                for base_url in urls:
                    if request.cancel_event and request.cancel_event.is_set():
                        raise InterruptedError('voice_cancelled')
                    if request.deadline_monotonic and time.monotonic() >= request.deadline_monotonic:
                        raise TimeoutError('voice_expired')
                    trace.update(stage='checking_channel')
                    capabilities = cached[1] if cached and base_url == cached[0] else self._fetch_capabilities(client, base_url)
                    ordered_payloads = self._prioritize_payloads(payloads, capabilities)
                    if not ordered_payloads:
                        return finish('delivery_failed', 'unsupported_audio_codec')
                    trace.update(stage='opening_channel', channel_open_started_ms=trace.ms())
                    session_id = self._open_session(client, base_url)
                    if session_id is None:
                        continue
                    trace.update(stage='channel_open', channel_opened=True, channel_opened_ms=trace.ms())
                    trace.data.pop('transport_error', None)
                    session_hold_seconds = 0.0
                    outcome = None
                    try:
                        for codec_name, payload in ordered_payloads:
                            duration = self._estimate_payload_duration_seconds(codec_name, payload)
                            trace.update(codec=codec_name, sample_rate_hz=8000, packet_ms=40,
                                paced_upload=True, audio_duration_seconds=round(duration, 3), payload_bytes=len(payload))
                            send_started = time.monotonic()
                            delivered, uncertain = self._send_audio_payload(client, base_url, payload, session_id,
                                timeout_seconds=request.timeout_seconds, duration_seconds=duration,
                                bytes_per_second=self._pcm_sample_rate*(2 if codec_name == 'pcm16le' else 1), trace=trace)
                            elapsed = time.monotonic()-send_started
                            trace.update(upload_response_ms=round(elapsed*1000, 2))
                            if uncertain:
                                outcome = ('unconfirmed', trace.data.get('transport_error', 'response_incomplete'))
                                break
                            if delivered:
                                with self._route_lock:
                                    if len(self._route_cache) >= 64:
                                        self._route_cache.pop(next(iter(self._route_cache)))
                                    self._route_cache[cache_key] = (base_url, capabilities, time.monotonic())
                                session_hold_seconds = max(0, self._build_session_hold_seconds(codec_name, payload)-elapsed)
                                trace.update(stage='device_acknowledged', playback_hold_seconds=round(session_hold_seconds, 2))
                                outcome = ('delivered', 'completed')
                                break
                            # Explicit device failure or a failed connection
                            # must not replay the same utterance in other codecs.
                            outcome = ('delivery_failed', trace.data.get('transport_error', 'device_rejected'))
                            break
                    finally:
                        self._close_session(raw_client, base_url, session_id,
                            timeout_seconds=request.timeout_seconds, session_hold_seconds=session_hold_seconds,
                            **({'cancel_event': request.cancel_event} if request.cancel_event else {}), trace=trace)
                    if outcome:
                        return finish(*outcome)
        except InterruptedError:
            trace.interrupted('cancelled')
            return finish('cancelled', 'cancelled')
        except TimeoutError:
            started_audio = trace.data['audio_submission_started']
            known_error = trace.data.get('transport_error')
            if not started_audio and known_error in {'connection_failed', 'connection_timeout', 'device_rejected'}:
                trace.interrupted(known_error)
                return finish('delivery_failed', known_error)
            reason = 'deadline_after_audio_started' if started_audio else 'deadline_before_upload'
            trace.interrupted(reason)
            outcome = interrupted_outcome(trace.data, timeout=True)
            return finish(outcome if outcome != 'failed' else 'delivery_failed', reason)
        except Exception:
            trace.interrupted('transport_failed')
            outcome = interrupted_outcome(trace.data)
            return finish(outcome if outcome != 'failed' else 'delivery_failed', 'transport_failed')
        return finish('delivery_failed', trace.data.get('transport_error', 'channel_unavailable'))

    def _candidate_base_urls(self, connection: CameraConnectionInfo) -> list[str]:
        base_urls = []
        for port in connection.candidate_http_ports:
            if port in (None, 80):
                base_url = f"http://{connection.host}"
            elif port == 443:
                base_url = f"https://{connection.host}"
            else:
                base_url = f"http://{connection.host}:{port}"
            if base_url not in base_urls:
                base_urls.append(base_url)
        return base_urls

    def _fetch_capabilities(self, client: httpx.Client, base_url: str) -> str:
        trace = getattr(getattr(client, 'control', None), 'transport_trace', None)
        for path in (
            "/ISAPI/System/TwoWayAudio/channels/1",
            "/ISAPI/System/TwoWayAudio/channels/1/capabilities",
            "/ISAPI/System/TwoWayAudio/channels/1?format=json",
        ):
            try:
                response = client.get(f"{base_url}{path}")
            except (InterruptedError, TimeoutError):
                raise
            except httpx.ConnectTimeout:
                if trace: trace.update(transport_error='connection_timeout')
                continue
            except httpx.RequestError:
                if trace: trace.update(transport_error='connection_failed')
                continue
            except Exception:
                continue
            if trace: trace.update(channel_query_http_status=response.status_code)
            if response.status_code in {401, 403}:
                if trace: trace.update(transport_error='device_rejected')
            if 200 <= response.status_code < 300:
                return response.text
        return ""

    def _open_session(self, client: httpx.Client, base_url: str) -> Optional[str]:
        trace = getattr(getattr(client, 'control', None), 'transport_trace', None)
        for path in (
            "/ISAPI/System/TwoWayAudio/channels/1/open",
            "/ISAPI/System/TwoWayAudio/channels/1/open?format=json",
        ):
            try:
                response = client.put(f"{base_url}{path}")
            except (InterruptedError, TimeoutError):
                raise
            except httpx.ConnectTimeout:
                if trace: trace.update(transport_error='connection_timeout')
                continue
            except httpx.RequestError:
                if trace: trace.update(transport_error='connection_failed')
                continue
            except Exception:
                continue
            if trace: trace.update(channel_open_http_status=response.status_code)
            if not self._response_accepted(response):
                if trace: trace.update(transport_error='device_rejected')
                continue
            session_id = self._extract_session_id(response.text)
            return session_id
        return None

    def _close_session(
        self,
        client: httpx.Client,
        base_url: str,
        session_id: str,
        *,
        timeout_seconds: float,
        session_hold_seconds: float = 0.0,
        cancel_event=None,
        trace=None,
    ):
        if cancel_event is not None:
            cancel_event.wait(max(0.0, session_hold_seconds))
        else:
            self._hold_session_for_playback(session_hold_seconds)
        params = {"sessionId": session_id} if session_id else None
        if trace: trace.update(close_started_ms=trace.ms())
        close_timeout = self._build_cleanup_timeout(timeout_seconds)
        for path in (
            "/ISAPI/System/TwoWayAudio/channels/1/close",
            "/ISAPI/System/TwoWayAudio/channels/1/close?format=json",
        ):
            try:
                response = client.put(f"{base_url}{path}", params=params, timeout=close_timeout,
                    **({'_cleanup': True} if isinstance(client, _CancellableHTTPClient) else {}))
            except Exception:
                continue
            if trace: trace.update(close_http_status=response.status_code)
            if self._response_accepted(response):
                if trace: trace.update(close_succeeded=True, close_completed_ms=trace.ms())
                return
        if trace: trace.update(close_completed_ms=trace.ms(), close_succeeded=False)

    def _send_audio_payload(
        self,
        client: httpx.Client,
        base_url: str,
        payload: bytes,
        session_id: str,
        *,
        timeout_seconds: float,
        duration_seconds: float = 0,
        bytes_per_second: int = 8000,
        trace=None,
    ) -> tuple[bool, bool]:
        params = {"sessionId": session_id} if session_id else None
        headers = {"Content-Type": "application/octet-stream", 'Content-Length': str(len(payload))}
        request_timeout = self._build_audio_request_timeout(timeout_seconds, duration_seconds)
        control = client.control if isinstance(client, _ControlledClient) else None
        for path in (
            "/ISAPI/System/TwoWayAudio/channels/1/audioData",
            "/ISAPI/System/TwoWayAudio/channels/1/AudioData",
        ):
            for method in ("PUT", "POST"):
                try:
                    if trace:
                        trace.begin_audio_attempt()
                    response = client.request(
                        method,
                        f"{base_url}{path}",
                        content=_PacedAudio(payload, bytes_per_second, control, trace),
                        params=params,
                        headers=headers,
                        timeout=request_timeout,
                    )
                except httpx.ReadTimeout:
                    # Some Hikvision models keep the upload response open even
                    # after the speaker has already started playback.
                    reason = ('response_body_timeout' if trace and trace.data['response_headers_received']
                              else 'response_headers_timeout')
                    if trace: trace.interrupted(reason)
                    return False, True
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    if trace: trace.interrupted('connection_failed')
                    return False, False
                except (InterruptedError, TimeoutError):
                    raise
                except httpx.RequestError:
                    # A dropped/partially uploaded stream is not safe to replay.
                    if trace: trace.interrupted('protocol_error')
                    return False, bool(trace is None or trace.data['audio_submission_started'])
                except Exception:
                    if trace: trace.interrupted('response_too_large')
                    return False, bool(trace and trace.data['audio_submission_started'])
                if trace and not isinstance(getattr(client, 'client', client), _CancellableHTTPClient):
                    trace.update(response_headers_received=True, http_status=response.status_code,
                        response_body_complete=True, response_received=True, response_completed_ms=trace.ms())
                if self._response_accepted(response, trace):
                    return True, False
                if trace: trace.update(transport_error='device_rejected')
                if response.status_code not in {404, 405, 501}:
                    return False, False
        return False, False

    @staticmethod
    def _response_accepted(response, trace=None):
        if not 200 <= response.status_code < 300:
            return False
        text = response.text.strip()
        if text.startswith('{'):
            try:
                data = json.loads(text)
                data = data.get('ResponseStatus', data)
                if 'statusCode' in data:
                    value = int(data['statusCode'])
                    if trace and value >= 0: trace.update(device_status_code=value)
                    return value == 1
            except (ValueError, TypeError, AttributeError):
                return False
        try:
            root = ET.fromstring(text)
            if root.tag.split('}')[-1].lower() == 'html': return False
            for element in root.iter():
                if element.tag.split('}')[-1].lower() == 'statuscode':
                    try: value = int(element.text or '0')
                    except ValueError: return False
                    if trace and value >= 0: trace.update(device_status_code=value)
                    return value == 1
        except (ET.ParseError, ValueError):
            pass
        return True

    def _build_session_hold_seconds(self, codec_name: str, payload: bytes) -> float:
        duration_seconds = self._estimate_payload_duration_seconds(codec_name, payload)
        hold_seconds = duration_seconds + self._session_hold_padding_seconds
        return min(self._session_hold_max_seconds, max(0.0, hold_seconds))

    def _estimate_payload_duration_seconds(self, codec_name: str, payload: bytes) -> float:
        if not payload:
            return 0.0
        normalized_codec = str(codec_name or "").lower()
        if normalized_codec in {"alaw", "ulaw"}:
            return len(payload) / float(self._pcm_sample_rate)
        if normalized_codec == "pcm16le":
            bytes_per_second = self._pcm_sample_rate * self._pcm_sample_width
            return len(payload) / float(bytes_per_second)
        return 0.0

    def _hold_session_for_playback(self, hold_seconds: float):
        if hold_seconds <= 0:
            return
        time.sleep(hold_seconds)

    def _build_audio_request_timeout(self, timeout_seconds: float, duration_seconds: float = 0) -> httpx.Timeout:
        overall = max(0.5, float(timeout_seconds or 0.5))
        connect_timeout = min(3.0, overall)
        return httpx.Timeout(
            connect=connect_timeout,
            read=min(60.0, max(overall, duration_seconds+3)),
            write=overall,
            pool=connect_timeout,
        )

    def _build_cleanup_timeout(self, timeout_seconds: float) -> httpx.Timeout:
        cleanup_timeout = min(1.0, max(0.25, float(timeout_seconds or 0.25)))
        return httpx.Timeout(
            connect=cleanup_timeout,
            read=cleanup_timeout,
            write=cleanup_timeout,
            pool=cleanup_timeout,
        )

    def _extract_session_id(self, response_text: str) -> str:
        if not response_text:
            return ""
        try:
            root = ET.fromstring(response_text)
        except ET.ParseError:
            return ""
        for element in root.iter():
            if element.tag.lower().endswith("sessionid") and element.text:
                return element.text.strip()
        return ""

    def _build_candidate_payloads(self, audio_path: Path) -> list[tuple[str, bytes]]:
        pcm = self._prepend_leading_silence(self._read_pcm_mono_8k(audio_path))
        payloads = [("alaw", audioop.lin2alaw(pcm, 2))]
        payloads.append(("ulaw", audioop.lin2ulaw(pcm, 2)))
        payloads.append(("pcm16le", pcm))
        return payloads

    def _prepend_leading_silence(self, pcm: bytes) -> bytes:
        sample_count = max(1, int(self._pcm_sample_rate * self._leading_silence_ms / 1000))
        silence = b"\x00" * (sample_count * self._pcm_sample_width)
        return silence + pcm

    def _prioritize_payloads(self, payloads: list[tuple[str, bytes]], capabilities_text: str) -> list[tuple[str, bytes]]:
        if not capabilities_text:
            return payloads

        normalized = capabilities_text.lower()
        # Prefer an explicit CURRENT channel codec over advertised supported
        # alternatives. Unknown active codecs must fail, not play wrong bytes.
        try:
            root = ET.fromstring(capabilities_text)
            values = {e.tag.split('}')[-1].lower(): (e.text or '').strip().lower() for e in root.iter()}
            active = values.get('audiocompressiontype') or values.get('audioencodingtype')
            if active:
                key = active.replace('.', '').replace('-', '').replace('_', '')
                codec = {'g711alaw':'alaw','g711a':'alaw','alaw':'alaw','g711ulaw':'ulaw',
                         'g711u':'ulaw','ulaw':'ulaw','mulaw':'ulaw','pcm':'pcm16le','pcm16le':'pcm16le'}.get(key)
                if codec is None: return []
                rate = values.get('audiosamplingrate') or values.get('samplerate') or values.get('samplingrate')
                if rate and rate not in {'8','8khz','8.0','8000','8000hz'}: return []
                return [(name, blob) for name, blob in payloads if name == codec]
        except ET.ParseError:
            pass
        preferred = []
        for codec_name, payload in payloads:
            if codec_name == "alaw" and "alaw" in normalized:
                preferred.insert(0, (codec_name, payload))
            elif codec_name == "ulaw" and "ulaw" in normalized:
                preferred.insert(0, (codec_name, payload))
            elif codec_name == "pcm16le" and ("pcm" in normalized or "raw" in normalized):
                preferred.insert(0, (codec_name, payload))
            else:
                preferred.append((codec_name, payload))

        ordered = []
        for codec_name, payload in preferred:
            if codec_name not in [name for name, _ in ordered]:
                ordered.append((codec_name, payload))
        return ordered

    def _read_pcm_mono_8k(self, audio_path: Path) -> bytes:
        with wave.open(str(audio_path), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            frame_rate = wav_file.getframerate()
            frames = wav_file.readframes(wav_file.getnframes())
        if channels not in (1, 2) or sample_width not in (1, 2, 3, 4) or frame_rate <= 0:
            raise ValueError('unsupported_source_audio_format')
        if sample_width == 1:
            frames = audioop.bias(frames, 1, -128)  # WAV 8-bit PCM is unsigned.

        if channels > 1:
            frames = audioop.tomono(frames, sample_width, 0.5, 0.5)
            channels = 1
        if sample_width != 2:
            frames = audioop.lin2lin(frames, sample_width, 2)
            sample_width = 2
        if frame_rate != 8000:
            frames, _ = audioop.ratecv(frames, sample_width, channels, frame_rate, 8000, None)

        return frames
