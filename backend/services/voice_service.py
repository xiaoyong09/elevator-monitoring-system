"""
Voice service.

Provides local TTS playback and camera-side talkback delivery for alarms and
manual voice tests.
"""

from __future__ import annotations

import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Dict, Optional

import httpx

try:
    import pyttsx3

    PYTTSX3_AVAILABLE = True
except ImportError:
    PYTTSX3_AVAILABLE = False

try:
    from gtts import gTTS

    GTTS_AVAILABLE = True
except ImportError:
    GTTS_AVAILABLE = False


def _is_windows_runtime() -> bool:
    return os.name == "nt"


def _windows_powershell() -> str:
    """Packaged Windows audio must not depend on an interactive user's PATH."""
    candidate = Path(os.environ.get('SystemRoot', r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    return str(candidate) if candidate.is_file() else 'powershell'


from .camera_talkback import (
    BlockedCameraTalkbackAdapter,
    HikvisionISAPITalkbackAdapter,
    TalkbackRequest,
    parse_rtsp_connection,
)
from .camera_capability_service import CameraCapabilityService
from .camera_delivery_service import CameraDeliveryService
from .voice_runtime_service import VoiceRuntimeService


class DefaultCameraAudioRenderer:
    """Render text into a temporary WAV file for camera talkback delivery."""

    def __init__(self, service: "VoiceService"):
        self.service = service

    def render(self, *, text: str, preset_key: str) -> str:
        if not text:
            raise RuntimeError("empty_text")

        temp_dir = Path(tempfile.mkdtemp(prefix="camera-talkback-"))
        output_path = temp_dir / "speech.wav"

        if _is_windows_runtime():
            self._render_with_windows_speech(text=text, output_path=output_path)
            if output_path.exists() and output_path.stat().st_size > 0:
                return str(output_path)

        if PYTTSX3_AVAILABLE:
            try:
                engine = pyttsx3.init()
                engine.setProperty("volume", self.service._volume)
                self.service._select_chinese_voice(engine)
                engine.save_to_file(text, str(output_path))
                engine.runAndWait()
                engine.stop()
                if output_path.exists() and output_path.stat().st_size > 0:
                    return str(output_path)
            except Exception:
                pass

        raise RuntimeError("camera_audio_render_failed")

    def render_controlled(self, *, text, preset_key, cancel, deadline):
        if not _is_windows_runtime():
            return self.render(text=text, preset_key=preset_key)
        folder = Path(tempfile.mkdtemp(prefix='camera-talkback-'))
        path = folder/'speech.wav'
        try:
            self._render_with_windows_speech(text=text, output_path=path, cancel=cancel, deadline=deadline)
            if not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError('camera_audio_render_failed')
            return str(path)
        except BaseException:
            self.service._cleanup_camera_audio_asset(path)
            raise

    def _render_with_windows_speech(self, *, text: str, output_path: Path, cancel=None, deadline=None):
        escaped_text = text.replace("'", "''")
        escaped_path = str(output_path).replace("'", "''")
        script = (
            "$ErrorActionPreference='Stop'; "
            "Add-Type -AssemblyName System.Speech; "
            "$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$voice = $speech.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } "
            "| Where-Object { $_.Culture.Name -like 'zh*' } | Select-Object -First 1; "
            "if ($voice) { $speech.SelectVoice($voice.Name) }; "
            f"$speech.Volume = {int(self.service._volume * 100)}; "
            f"$speech.SetOutputToWaveFile('{escaped_path}'); "
            f"$speech.Speak('{escaped_text}'); "
            "$speech.Dispose()"
        )
        if cancel is not None:
            return _run_controlled_process([_windows_powershell(), '-NoProfile', '-Command', script], cancel, deadline)
        subprocess.run(
            [_windows_powershell(), "-NoProfile", "-Command", script],
            check=True,
            capture_output=True,
            timeout=20,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )


def _run_controlled_process(command, cancel, deadline):
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        while process.poll() is None:
            if cancel.wait(.03):
                raise InterruptedError('cancelled')
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError('expired')
        if process.returncode:
            raise RuntimeError('speech_process_failed')
        return True
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


class CustomHttpSpeechRenderer:
    """Render speech through a user-configured HTTP TTS endpoint."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        voice_id: str,
        audio_format: str = "wav",
        speed: float = 1.0,
        timeout_seconds: float = 20.0,
    ):
        self.endpoint = str(endpoint or "").strip()
        self.api_key = str(api_key or "").strip()
        self.voice_id = str(voice_id or "").strip()
        self.audio_format = str(audio_format or "wav").strip().lower() or "wav"
        self.speed = float(speed or 1.0)
        self.timeout_seconds = float(timeout_seconds or 20.0)
        self.last_render_message = ""

    def get_missing_configuration(self) -> Optional[str]:
        if not self.endpoint:
            return "custom_tts_endpoint_missing"
        if not self.api_key:
            return "custom_tts_api_key_missing"
        if not self.voice_id:
            return "custom_tts_voice_id_missing"
        return None

    def render(self, *, text: str, preset_key: str) -> str:
        if not text:
            raise RuntimeError("empty_text")

        missing = self.get_missing_configuration()
        if missing:
            raise RuntimeError(missing)

        temp_dir = Path(tempfile.mkdtemp(prefix="custom-tts-"))
        suffix = f".{self.audio_format}" if self.audio_format else ".wav"
        output_path = temp_dir / f"speech{suffix}"
        payload = {
            "text": text,
            "voice_id": self.voice_id,
            "preset_key": preset_key,
            "format": self.audio_format,
            "speed": self.speed,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "audio/wav,application/json",
        }

        with httpx.Client(timeout=self.timeout_seconds, trust_env=False) as client:
            response = client.post(self.endpoint, json=payload, headers=headers)
            response.raise_for_status()

        audio_bytes = self._extract_audio_bytes(response)
        if not audio_bytes:
            raise RuntimeError("custom_tts_empty_audio")

        output_path.write_bytes(audio_bytes)
        self.last_render_message = "custom_http_rendered"
        return str(output_path)

    def _extract_audio_bytes(self, response) -> bytes:
        content_type = str(getattr(response, "headers", {}).get("content-type", "")).lower()
        if "json" not in content_type:
            return bytes(getattr(response, "content", b"") or b"")

        data = response.json()
        audio_base64 = data.get("audio_base64") or data.get("audio")
        if not audio_base64 and isinstance(data.get("data"), dict):
            audio_base64 = data["data"].get("audio_base64") or data["data"].get("audio")
        if not audio_base64:
            return b""

        import base64

        return base64.b64decode(audio_base64)


class VoiceService:
    """Voice playback and camera talkback dispatcher."""

    CAMERA_VENDOR_MATRIX = {
        "hikvision": {
            "label": "海康威视",
            "hints": ("/streaming/channels/", "hikvision", "isapi"),
            "route_strategy": "vendor_sdk_required",
            "protocol_family": "isapi_sdk",
            "delivery_mode": "camera_talkback",
            "adapter_key": "hikvision_isapi_talkback",
            "required_prerequisites": [
                "设备支持音频输入或双向对讲",
                "摄像机账号具备对讲权限",
                "摄像机已启用音频输入和扬声器外放",
                "系统能够渲染并发送摄像机对讲音频",
            ],
            "actions": [
                "确认摄像机 Web 管理端口和对讲权限可用。",
                "如首次外放失败，优先核对账号权限、音频开关和扬声器配置。",
            ],
        },
        "dahua": {
            "label": "大华",
            "hints": ("/cam/realmonitor", "dahua", "subtype=", "channel="),
            "route_strategy": "vendor_sdk_required",
            "protocol_family": "netsdk",
            "delivery_mode": "camera_talkback",
            "adapter_key": "dahua_netsdk_talkback",
            "required_prerequisites": [
                "设备支持音频输入或双向对讲",
                "摄像机账号具备对讲权限",
                "设备或配套录像机暴露出可用的对讲链路",
                "系统已接入可用的大华对讲实现",
            ],
            "actions": [
                "若当前型号无法直连外放，优先确认是否必须通过 NVR 或厂商 SDK。",
                "不要把本机扬声器测试结果当作摄像机外放成功。",
            ],
        },
        "ezviz": {
            "label": "萤石",
            "hints": ("ezviz", "ezopen://", "open.ys7.com", "ys7"),
            "route_strategy": "cloud_platform_required",
            "protocol_family": "ezviz_open_platform",
            "delivery_mode": "cloud_talkback",
            "adapter_key": "ezviz_open_platform_talkback",
            "required_prerequisites": [
                "设备型号支持语音对讲",
                "已开通萤石开放平台语音能力",
                "已准备 deviceSerial、channelNo 和 accessToken",
                "系统已接入萤石云语音适配器",
            ],
            "actions": [
                "若现场使用海康兼容局域网接入链路，可改走海康兼容方式验证外放。",
                "若只能走萤石云平台，则需补充云平台语音适配器。",
            ],
        },
    }
    CAMERA_VENDOR_HINTS = CAMERA_VENDOR_MATRIX
    CAMERA_VENDOR_ALIASES = {
        "hikvision": ("hikvision", "hik", "海康", "海康威视"),
        "dahua": ("dahua", "dh", "大华"),
        "ezviz": ("ezviz", "萤石", "萤石云", "ezviz cloud", "ys7"),
    }
    CAMERA_MODEL_ROUTE_OVERRIDES = {
        ("hikvision", "k32hv2-lt 4mm"): {
            "route_strategy": "vendor_sdk_required",
            "protocol_family": "isapi_sdk",
            "delivery_mode": "camera_talkback",
            "adapter_key": "hikvision_isapi_talkback",
            "required_prerequisites": [
                "设备支持音频输入或双向对讲",
                "摄像机账号具备对讲权限",
                "摄像机已启用音频输入和扬声器外放",
                "系统能够渲染并发送摄像机对讲音频",
            ],
            "actions": [
                "K32HV2-LT 4MM 现场优先通过局域网管理口核对双向语音和扬声器设置。",
                "如首次外放失败，优先核对账号权限、音频开关和扬声器配置。",
            ],
        },
        ("dahua", "dh-p20a2-w"): {
            "route_strategy": "vendor_sdk_required",
            "protocol_family": "netsdk",
            "delivery_mode": "camera_talkback",
            "adapter_key": "dahua_netsdk_talkback",
            "required_prerequisites": [
                "设备支持音频输入或双向对讲",
                "设备或配套录像机暴露出可用的对讲链路",
                "系统已接入可用的大华对讲实现",
            ],
            "actions": [
                "DH-P20A2-W 现场先按需准备大华 NVR 或 NetSDK 对讲链路，再验证摄像机外放。",
                "不要把本机扬声器测试结果当作摄像机外放成功。",
            ],
        },
    }
    EZVIZ_HIKVISION_LOCAL_MODELS = {"cs-h4-v201-1h3wkfl"}
    CAMERA_DELIVERY_BLOCKED_STATUSES = {
        "adapter_missing",
        "cloud_only_blocked",
        "device_audio_disabled",
        "nvr_required",
        "vendor_unknown",
    }

    PRESET_MESSAGES = {
        "trap_warning": "检测到疑似异常，需值守人员复核。请保持冷静，如需帮助请按紧急呼叫按钮，不要强行扒门。",
        "trap_reminder": "系统检测到您可能被困在电梯内，请保持冷静，救援人员正在赶来。",
        "trap_tip": "请保持冷静，救援人员正在路上。",
        "door_block": "电梯门疑似受阻，请注意安全，联系值守人员检查门口、门缝及地坎。",
        "smoking": "为了您和他人的健康，请勿在电梯内吸烟。谢谢配合。",
        "welcome": "欢迎使用智能电梯监控系统。",
        "test": "这是一次摄像机或本机语音播报测试。",
    }

    def __init__(
        self,
        enabled: bool = True,
        engine: str = "pyttsx3",
        *,
        tts_provider: str = "local",
        custom_tts_provider: str = "",
        custom_tts_endpoint: str = "",
        custom_tts_api_key: str = "",
        custom_tts_voice_id: str = "",
        custom_tts_format: str = "wav",
        custom_tts_speed: float = 1.0,
        preset_messages: Optional[Dict[str, str]] = None,
    ):
        self.enabled = enabled
        self.engine = engine
        self.tts_provider = self._normalize_tts_provider(tts_provider, custom_tts_provider)
        self.custom_tts_provider = str(custom_tts_provider or "").strip() or self.tts_provider
        self.custom_tts_endpoint = str(custom_tts_endpoint or "").strip()
        self.custom_tts_api_key = str(custom_tts_api_key or "").strip()
        self.custom_tts_voice_id = str(custom_tts_voice_id or "").strip()
        self.custom_tts_format = str(custom_tts_format or "wav").strip().lower() or "wav"
        self.custom_tts_speed = float(custom_tts_speed or 1.0)
        self.preset_messages = self._build_preset_messages(preset_messages)
        self._queue_maxsize = 32
        self._queue: queue.Queue[Optional[Dict[str, str]]] = queue.Queue(maxsize=self._queue_maxsize)
        self._queue_overflow_count = 0
        self._playing = False
        self._player_thread: Optional[threading.Thread] = None
        self._volume = 0.8
        self._dispatcher = None
        self._dispatch_stopped = False
        self._dispatcher_lock = threading.Lock()
        self._tts_engine = None
        self._camera_delivery_lock = threading.Lock()
        self._camera_audio_renderer = self._build_camera_audio_renderer()
        self._adapter_registry = self._build_adapter_registry()
        self.voice_runtime_service = VoiceRuntimeService(self)
        self.camera_capability_service = CameraCapabilityService(self)
        self.camera_delivery_service = CameraDeliveryService(self)

        if self.enabled and self.engine == "pyttsx3" and PYTTSX3_AVAILABLE and not _is_windows_runtime():
            self._init_pyttsx3()

    def _build_preset_messages(self, preset_messages: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        messages = self.PRESET_MESSAGES.copy()
        source = preset_messages if isinstance(preset_messages, dict) else {}
        for key, value in source.items():
            text = str(value or "").strip()
            if key in messages and text:
                messages[key] = text
        return messages

    def _normalize_tts_provider(self, tts_provider: str, custom_tts_provider: str = "") -> str:
        provider = str(tts_provider or "").strip().lower()
        custom_provider = str(custom_tts_provider or "").strip().lower()
        if provider in {"custom", "custom_cloud"}:
            provider = custom_provider or "custom_http"
        if provider in {"custom_http", "local"}:
            return provider
        return "local"

    def _build_camera_audio_renderer(self):
        if self.tts_provider == "custom_http":
            return CustomHttpSpeechRenderer(
                endpoint=self.custom_tts_endpoint,
                api_key=self.custom_tts_api_key,
                voice_id=self.custom_tts_voice_id,
                audio_format=self.custom_tts_format,
                speed=self.custom_tts_speed,
            )
        return DefaultCameraAudioRenderer(self)

    def _get_custom_tts_missing_configuration(self) -> Optional[str]:
        renderer = self._camera_audio_renderer
        getter = getattr(renderer, "get_missing_configuration", None)
        if callable(getter):
            return getter()
        return None

    def _get_tts_render_status_snapshot(self) -> Dict[str, object]:
        missing = self._get_custom_tts_missing_configuration() if self.tts_provider == "custom_http" else None
        render_status = "not_configured" if missing else "ready"
        render_message = missing or ""
        return {
            "tts_provider": self.tts_provider,
            "custom_tts_provider": self.custom_tts_provider,
            "tts_voice_id": self.custom_tts_voice_id if self.tts_provider == "custom_http" else "",
            "tts_render_status": render_status,
            "tts_render_message": render_message,
            "custom_tts_configured": missing is None if self.tts_provider == "custom_http" else False,
            "custom_tts_endpoint_configured": bool(self.custom_tts_endpoint),
            "custom_tts_api_key_configured": bool(self.custom_tts_api_key),
            "custom_tts_voice_id_configured": bool(self.custom_tts_voice_id),
        }

    def _build_adapter_registry(self) -> dict:
        return {
            "hikvision_isapi_talkback": HikvisionISAPITalkbackAdapter(),
            "dahua_netsdk_talkback": BlockedCameraTalkbackAdapter(
                key="dahua_netsdk_talkback",
                status="nvr_required",
                message="当前型号需要硬盘录像机或厂商 SDK 对讲链路",
                missing_requirements=["当前型号需要硬盘录像机或厂商 SDK 对讲链路"],
                suggested_actions=["先接入大华 NVR 或补充 NetSDK 对讲适配器。"],
            ),
            "ezviz_open_platform_talkback": BlockedCameraTalkbackAdapter(
                key="ezviz_open_platform_talkback",
                status="cloud_only_blocked",
                message="当前版本尚未接入萤石云开放平台语音对讲链路",
                missing_requirements=["当前版本尚未接入萤石云开放平台语音对讲链路"],
                suggested_actions=["补充萤石云平台语音适配器，或改用海康兼容局域网接入方式。"],
            ),
        }

    def _init_pyttsx3(self):
        try:
            self._tts_engine = pyttsx3.init()
            self._tts_engine.setProperty("volume", self._volume)
            self._select_chinese_voice(self._tts_engine)
        except Exception as exc:
            print(f"TTS init error: {exc}")
            self._tts_engine = None

    def _select_chinese_voice(self, engine):
        try:
            voices = engine.getProperty("voices")
        except Exception:
            return
        for voice in voices:
            voice_name = getattr(voice, "name", "").lower()
            voice_id = getattr(voice, "id", "").lower()
            if "chinese" in voice_name or "zh" in voice_id:
                engine.setProperty("voice", voice.id)
                break

    def _find_audio_player(self) -> Optional[list[str]]:
        if os.name == "nt":
            return None
        for candidate in ("ffplay", "mpg123", "mpv"):
            if shutil.which(candidate):
                return [candidate]
        return None

    def start(self) -> bool:
        return self.voice_runtime_service.start()

    def _start_runtime_impl(self) -> bool:
        self._dispatch_stopped = False
        if not self.enabled or not self.is_runtime_available():
            return False
        if self._player_thread and self._player_thread.is_alive():
            return True

        self._playing = True
        self._player_thread = threading.Thread(target=self._play_loop, daemon=True)
        self._player_thread.start()
        return True

    def stop(self):
        return self.voice_runtime_service.stop()

    def _stop_runtime_impl(self):
        with self._dispatcher_lock:
            self._dispatch_stopped = True
            if self._dispatcher:
                self._dispatcher.stop()
                self._dispatcher = None
        self._playing = False
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass

        if self._player_thread and self._player_thread.is_alive():
            self._player_thread.join(timeout=2)
        self._player_thread = None

    def get_dispatcher(self):
        from .voice_dispatcher import VoiceDispatcher
        with self._dispatcher_lock:
            if self._dispatch_stopped:
                raise RuntimeError('voice_dispatcher_stopped')
            if self._dispatcher is None:
                self._dispatcher = VoiceDispatcher(self)
            return self._dispatcher

    def prepare_alarm_audio(self):
        if not self.enabled:
            return []
        return [self.get_dispatcher().submit(event, target='local_speaker', scope='formal-prewarm', prepare=True)
                for event in ('trap_alarm', 'door_block', 'comfort', 'trap_reminder', 'smoking')]

    def _play_loop(self):
        while self._playing:
            try:
                task = self._queue.get(timeout=1)
            except queue.Empty:
                continue

            if task is None:
                continue

            try:
                self._execute_task(task)
            except Exception as exc:
                print(f"Voice task error: {exc}")

    def _execute_task(self, task: Dict[str, str]) -> bool:
        text = task.get("text", "")
        preset_key = task.get("preset", "")

        if preset_key and preset_key in self.preset_messages:
            text = self.preset_messages[preset_key]

        if not text:
            return False

        if self.tts_provider == "custom_http":
            return self._play_custom_http_tts(text, preset_key=preset_key)
        if self.engine == "gtts":
            return self._play_gtts(text)
        if self.engine == "pyttsx3":
            return self._play_pyttsx3(text)
        return False

    def _enqueue_task(self, task: Dict[str, str]) -> bool:
        try:
            self._queue.put_nowait(task)
            return True
        except queue.Full:
            self._queue_overflow_count += 1
            if self._queue_overflow_count <= 3 or self._queue_overflow_count % 100 == 0:
                print(
                    "Voice queue is full; dropping local playback task "
                    f"(maxsize={self._queue_maxsize})"
                )
            return False

    def _play_custom_http_tts(self, text: str, *, preset_key: str = "") -> bool:
        asset_path: Optional[Path] = None
        try:
            rendered_path = self._camera_audio_renderer.render(text=text, preset_key=preset_key)
            asset_path = Path(rendered_path)
            return self._play_rendered_audio_file(asset_path)
        except Exception as exc:
            print(f"Custom TTS play error: {exc}")
            return False
        finally:
            self._cleanup_camera_audio_asset(asset_path)

    def _play_rendered_audio_file(self, filepath: Path) -> bool:
        if os.name == "nt" and filepath.suffix.lower() == ".wav":
            escaped_path = str(filepath).replace("'", "''")
            script = (
                "$ErrorActionPreference='Stop'; "
                "Add-Type -AssemblyName System; "
                f"$player = New-Object System.Media.SoundPlayer('{escaped_path}'); "
                "$player.Load(); "
                "$player.PlaySync(); "
                "$player.Dispose()"
            )
            try:
                subprocess.run(
                    [_windows_powershell(), "-NoProfile", "-Command", script],
                    check=True,
                    capture_output=True,
                    timeout=30,
                )
                return True
            except Exception as exc:
                print(f"Rendered audio play error: {exc}")
                return False
        return self._play_audio_file(str(filepath))

    def play_prepared_audio(self, filepath, cancel):
        if _is_windows_runtime() and filepath.suffix.lower() == '.wav':
            escaped_path = str(filepath).replace("'", "''")
            script = ("$ErrorActionPreference='Stop'; Add-Type -AssemblyName System; "
                      f"$p=New-Object System.Media.SoundPlayer('{escaped_path}'); "
                      "$p.Load(); $p.PlaySync(); $p.Dispose()")
            return _run_controlled_process([_windows_powershell(), '-NoProfile', '-Command', script], cancel,
                                           time.monotonic()+45)
        return self._play_rendered_audio_file(filepath)

    def _play_pyttsx3(self, text: str) -> bool:
        if _is_windows_runtime():
            return self._play_with_windows_speech(text)

        if self._tts_engine:
            try:
                self._tts_engine.say(text)
                self._tts_engine.runAndWait()
                return True
            except Exception as exc:
                print(f"TTS play error: {exc}")
                self._reset_pyttsx3_engine()

        if _is_windows_runtime():
            return self._play_with_windows_speech(text)
        return False

    def _reset_pyttsx3_engine(self):
        engine = self._tts_engine
        self._tts_engine = None
        if engine:
            try:
                engine.stop()
            except Exception:
                pass
        if PYTTSX3_AVAILABLE:
            self._init_pyttsx3()

    def _play_with_windows_speech(self, text: str) -> bool:
        escaped_text = text.replace("'", "''")
        script = (
            "$ErrorActionPreference='Stop'; "
            "Add-Type -AssemblyName System.Speech; "
            "$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$voice = $speech.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } "
            "| Where-Object { $_.Culture.Name -like 'zh*' } | Select-Object -First 1; "
            "if ($voice) { $speech.SelectVoice($voice.Name) }; "
            f"$speech.Volume = {int(self._volume * 100)}; "
            "$speech.SetOutputToDefaultAudioDevice(); "
            f"$speech.Speak('{escaped_text}'); "
            "$speech.Dispose()"
        )
        try:
            subprocess.run(
                [_windows_powershell(), "-NoProfile", "-Command", script],
                check=True,
                capture_output=True,
                timeout=20,
            )
            return True
        except Exception as exc:
            print(f"Windows speech play error: {exc}")
            return False

    def _play_gtts(self, text: str, lang: str = "zh-CN") -> bool:
        if not GTTS_AVAILABLE:
            return False

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as temp_file:
                temp_path = temp_file.name

            tts = gTTS(text=text, lang=lang)
            tts.save(temp_path)
            return self._play_audio_file(temp_path)
        except Exception as exc:
            print(f"gTTS error: {exc}")
            return False
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

    def _play_audio_file(self, filepath: str) -> bool:
        if os.name == "nt":
            return False

        player = self._find_audio_player()
        if not player:
            return False

        try:
            if player[0] == "ffplay":
                command = player + ["-nodisp", "-autoexit", "-loglevel", "error", filepath]
            elif player[0] == "mpv":
                command = player + ["--no-video", filepath]
            else:
                command = player + [filepath]

            subprocess.run(command, check=True, capture_output=True)
            return True
        except Exception as exc:
            print(f"Play audio error: {exc}")
            return False

    def is_runtime_available(self) -> bool:
        return self.voice_runtime_service.is_runtime_available()

    def _is_runtime_available_impl(self) -> bool:
        if not self.enabled:
            return False
        if self.tts_provider == "custom_http":
            return self._get_custom_tts_missing_configuration() is None
        if self.engine == "pyttsx3":
            return self._tts_engine is not None or _is_windows_runtime()
        if self.engine == "gtts":
            return GTTS_AVAILABLE and self._find_audio_player() is not None
        return False

    def get_runtime_status(self) -> Dict[str, object]:
        return self.voice_runtime_service.get_runtime_status()

    def _get_runtime_status_impl(self) -> Dict[str, object]:
        return {
            "enabled": self.enabled,
            "engine": self.engine,
            "runtime_available": self.is_runtime_available(),
            "player_running": bool(self._player_thread and self._player_thread.is_alive()),
            "queue_size": self._queue.qsize(),
            "queue_maxsize": self._queue_maxsize,
            "queue_overflow_count": self._queue_overflow_count,
            "volume": self._volume,
            "pyttsx3_available": PYTTSX3_AVAILABLE,
            "gtts_available": GTTS_AVAILABLE,
            "camera_adapter_keys": sorted(self._adapter_registry.keys()),
            **self._get_tts_render_status_snapshot(),
        }

    def _normalize_camera_vendor(self, value: str) -> str:
        normalized = str(value or "").strip().lower()
        if not normalized:
            return ""
        for vendor_key, aliases in self.CAMERA_VENDOR_ALIASES.items():
            if normalized == vendor_key or normalized in aliases:
                return vendor_key
        return normalized

    def _normalize_camera_model(self, value: str) -> str:
        return " ".join(str(value or "").strip().lower().split())

    def _infer_camera_vendor_from_rtsp(self, elevator=None) -> tuple[str, str]:
        if not elevator:
            return "unknown", "未评估"

        target_text = " ".join(
            str(value or "")
            for value in (
                getattr(elevator, "rtsp_url", ""),
                getattr(elevator, "camera_ip", ""),
            )
        ).lower()

        for vendor_key, vendor_meta in self.CAMERA_VENDOR_MATRIX.items():
            if any(hint in target_text for hint in vendor_meta["hints"]):
                return vendor_key, vendor_meta["label"]

        return "unknown", "未识别"

    def _is_hikvision_local_rtsp(self, rtsp_url: str) -> bool:
        normalized = str(rtsp_url or "").strip().lower()
        return normalized.startswith("rtsp://") and "/streaming/channels/" in normalized

    def _resolve_camera_identity(self, elevator=None) -> tuple[str, str, str, str]:
        if not elevator:
            return "unknown", "未评估", "", "not_selected"

        explicit_vendor = self._normalize_camera_vendor(getattr(elevator, "camera_vendor", ""))
        explicit_model_raw = str(getattr(elevator, "camera_model", "") or "").strip()
        if explicit_vendor:
            vendor_meta = self.CAMERA_VENDOR_MATRIX.get(explicit_vendor, {})
            vendor_label = str(vendor_meta.get("label", explicit_vendor or "未识别"))
            source = "camera_vendor_model" if explicit_model_raw else "camera_vendor"
            return explicit_vendor, vendor_label, explicit_model_raw, source

        inferred_vendor, inferred_label = self._infer_camera_vendor_from_rtsp(elevator)
        source = "rtsp_hint" if inferred_vendor != "unknown" else "unidentified"
        return inferred_vendor, inferred_label, explicit_model_raw, source

    def _get_vendor_capability_blueprint(
        self,
        elevator,
        vendor_key: str,
        vendor_label: str,
        camera_model: str,
        identification_source: str,
        elevator_selected: bool,
    ) -> Dict[str, object]:
        vendor_meta = self.CAMERA_VENDOR_MATRIX.get(vendor_key)
        if vendor_meta:
            blueprint = {
                "camera_vendor": vendor_key,
                "camera_vendor_label": vendor_label,
                "camera_model": camera_model,
                "camera_identification_source": identification_source,
                "camera_route_strategy": vendor_meta["route_strategy"],
                "camera_protocol_family": vendor_meta["protocol_family"],
                "camera_delivery_mode": vendor_meta["delivery_mode"],
                "camera_adapter_key": vendor_meta["adapter_key"],
                "camera_required_prerequisites": list(vendor_meta["required_prerequisites"]),
                "camera_suggested_actions": list(vendor_meta["actions"]),
            }
            normalized_model = self._normalize_camera_model(camera_model)
            model_override = self.CAMERA_MODEL_ROUTE_OVERRIDES.get((vendor_key, normalized_model))
            if model_override:
                blueprint.update(
                    {
                        "camera_route_strategy": model_override["route_strategy"],
                        "camera_protocol_family": model_override["protocol_family"],
                        "camera_delivery_mode": model_override["delivery_mode"],
                        "camera_adapter_key": model_override["adapter_key"],
                        "camera_required_prerequisites": list(model_override["required_prerequisites"]),
                        "camera_suggested_actions": list(model_override["actions"]),
                    }
                )

            if (
                vendor_key == "ezviz"
                and normalized_model in self.EZVIZ_HIKVISION_LOCAL_MODELS
                and self._is_hikvision_local_rtsp(getattr(elevator, "rtsp_url", ""))
            ):
                blueprint.update(
                    {
                        "camera_route_strategy": "local_hikvision_compatible",
                        "camera_protocol_family": "isapi_sdk",
                        "camera_delivery_mode": "camera_talkback",
                        "camera_adapter_key": "hikvision_isapi_talkback",
                        "camera_required_prerequisites": [
                            "局域网 RTSP 使用海康兼容路径",
                            "设备已启用音频输入和扬声器外放",
                            "摄像机账号具备对讲权限",
                            "系统能够渲染并发送摄像机对讲音频",
                        ],
                        "camera_suggested_actions": [
                            "CS-H4-V201-1H3WKFL 现场请优先使用海康兼容局域网 RTSP 地址验证外放。",
                            "如仍无声，优先核对设备扬声器、对讲权限和管理口连通性。",
                        ],
                    }
                )

            return blueprint

        return {
            "camera_vendor": vendor_key,
            "camera_vendor_label": vendor_label,
            "camera_model": camera_model,
            "camera_identification_source": identification_source,
            "camera_route_strategy": "not_selected" if not elevator_selected else "vendor_unknown",
            "camera_protocol_family": "",
            "camera_delivery_mode": "local_only" if not elevator_selected else "",
            "camera_adapter_key": "",
            "camera_required_prerequisites": [],
            "camera_suggested_actions": [],
        }

    def _build_camera_capability_matrix(
        self,
        blueprint: Dict[str, object],
        camera_delivery_status: str,
        missing_requirements: list[str],
        *,
        adapter_available: bool,
        supported: bool,
    ) -> Dict[str, object]:
        return {
            "vendor": blueprint["camera_vendor"],
            "vendor_label": blueprint["camera_vendor_label"],
            "model": blueprint.get("camera_model", ""),
            "identification_source": blueprint.get("camera_identification_source", ""),
            "route_strategy": blueprint["camera_route_strategy"],
            "protocol_family": blueprint["camera_protocol_family"],
            "delivery_mode": blueprint["camera_delivery_mode"],
            "adapter_key": blueprint["camera_adapter_key"],
            "required_prerequisites": list(blueprint["camera_required_prerequisites"]),
            "missing_requirements": list(missing_requirements),
            "adapter_available": adapter_available,
            "supported": supported,
            "status": camera_delivery_status,
        }

    def describe_delivery_capability(self, elevator=None) -> Dict[str, object]:
        return self.camera_capability_service.describe_delivery_capability(elevator=elevator)

    def _describe_delivery_capability_impl(self, elevator=None) -> Dict[str, object]:
        status = self.get_runtime_status()
        vendor_key, vendor_label, camera_model, identification_source = self._resolve_camera_identity(elevator)
        has_audio = None if elevator is None else bool(getattr(elevator, "has_audio", False))
        blueprint = self._get_vendor_capability_blueprint(
            elevator=elevator,
            vendor_key=vendor_key,
            vendor_label=vendor_label,
            camera_model=camera_model,
            identification_source=identification_source,
            elevator_selected=elevator is not None,
        )
        vendor_meta = self.CAMERA_VENDOR_MATRIX.get(vendor_key)
        suggested_actions: list[str] = []
        missing_requirements: list[str] = []
        camera_delivery_status = "not_evaluated"
        camera_delivery_supported = False
        adapter_available = False
        adapter = None

        if blueprint["camera_adapter_key"]:
            adapter = self._adapter_registry.get(blueprint["camera_adapter_key"])
            adapter_available = adapter is not None

        if elevator is None:
            delivery_summary = "未选择电梯，无法验证摄像机外放；请先选择具体电梯后再测试。"
            missing_requirements.append("未选择电梯")
            suggested_actions = ["如需验证摄像机外放，请先选择具体电梯。"]
        elif vendor_meta is None:
            camera_delivery_status = "vendor_unknown"
            missing_requirements.append("缺少摄像头厂商、型号或对讲协议信息")
            delivery_summary = "未识别摄像头厂商或对讲协议，本次不会尝试摄像机外放。"
            suggested_actions = [
                "补充摄像头厂商、型号和 RTSP/对讲协议信息后再测试。",
                "不要把本机扬声器测试结果当作摄像机外放成功。",
            ]
        elif not has_audio:
            camera_delivery_status = "device_audio_disabled"
            missing_requirements.append("设备未声明音频输入或双向对讲能力")
            delivery_summary = f"已识别为 {vendor_label} 设备，但当前电梯未声明音频或对讲能力。"
            suggested_actions = [
                "先确认现场摄像机型号是否真的支持音频输入或双向对讲。",
                *blueprint["camera_suggested_actions"],
            ]
        elif not adapter:
            if blueprint["camera_route_strategy"] == "cloud_platform_required":
                camera_delivery_status = "cloud_only_blocked"
                delivery_summary = f"已识别为 {vendor_label} 设备，但当前版本尚未接入云平台语音链路。"
            else:
                camera_delivery_status = "adapter_missing"
                delivery_summary = f"已识别为 {vendor_label} 设备，但当前版本缺少对应的摄像机语音适配器。"
            missing_requirements.append(f"缺少 {blueprint['camera_adapter_key']} 适配器")
            suggested_actions = list(blueprint["camera_suggested_actions"])
        else:
            adapter_description = adapter.describe(elevator)
            camera_delivery_supported = bool(adapter_description.get("supported"))
            camera_delivery_status = str(
                adapter_description.get("status", "ready" if camera_delivery_supported else "adapter_missing")
            )
            missing_requirements = list(adapter_description.get("missing_requirements", []))
            suggested_actions = (
                list(adapter_description.get("suggested_actions", []))
                or list(blueprint["camera_suggested_actions"])
            )

            if camera_delivery_supported:
                delivery_summary = f"已识别为 {vendor_label} 设备，当前版本可优先尝试摄像机语音外放。"
            else:
                delivery_summary = str(
                    adapter_description.get("message") or f"{vendor_label} 设备当前仍不满足摄像机外放条件。"
                )

        if not status["enabled"]:
            suggested_actions = [
                "先启用系统语音播报和 TTS，再执行摄像机语音测试。",
                *suggested_actions,
            ]
        elif not status["runtime_available"]:
            suggested_actions = [
                "检查当前电脑的 TTS 运行依赖，确保能先把文本渲染成语音。",
                *suggested_actions,
            ]

        capability_matrix = self._build_camera_capability_matrix(
            blueprint=blueprint,
            camera_delivery_status=camera_delivery_status,
            missing_requirements=missing_requirements,
            adapter_available=adapter_available,
            supported=camera_delivery_supported,
        )

        delivery_target = "local_speaker" if status["runtime_available"] else "none"
        if elevator is None or (elevator is not None and not camera_delivery_supported):
            delivery_target = "none"

        return {
            "delivery_target": delivery_target,
            "delivery_summary": delivery_summary,
            "camera_vendor": blueprint["camera_vendor"],
            "camera_vendor_label": blueprint["camera_vendor_label"],
            "camera_model": blueprint["camera_model"],
            "camera_identification_source": blueprint["camera_identification_source"],
            "camera_declares_audio": has_audio,
            "camera_delivery_supported": camera_delivery_supported,
            "camera_delivery_status": camera_delivery_status,
            "camera_route_strategy": blueprint["camera_route_strategy"],
            "camera_protocol_family": blueprint["camera_protocol_family"],
            "camera_delivery_mode": blueprint["camera_delivery_mode"],
            "camera_adapter_key": blueprint["camera_adapter_key"],
            "camera_required_prerequisites": list(blueprint["camera_required_prerequisites"]),
            "camera_missing_requirements": missing_requirements,
            "camera_capability_matrix": capability_matrix,
            "suggested_actions": suggested_actions,
        }

    def build_test_preflight(self, elevator=None) -> Dict[str, object]:
        return self.camera_capability_service.build_test_preflight(elevator=elevator)

    def _build_test_preflight_impl(self, elevator=None) -> Dict[str, object]:
        status = self.get_runtime_status()
        capability = self.describe_delivery_capability(elevator=elevator)
        camera_status = str(capability.get("camera_delivery_status", "") or "")
        camera_blocked = (
            elevator is not None
            and not capability.get("camera_delivery_supported")
            and camera_status in self.CAMERA_DELIVERY_BLOCKED_STATUSES
        )

        message = "camera_delivery_blocked"
        if elevator is None:
            message = "camera_delivery_blocked"
        elif camera_blocked:
            message = "camera_delivery_blocked"
        elif not self.enabled:
            message = "voice_disabled"
        elif not status["runtime_available"]:
            message = "voice_runtime_unavailable"
        elif capability.get("camera_delivery_supported"):
            message = "camera_delivery_ready"
        elif capability.get("camera_delivery_status") == "not_evaluated":
            message = "local_speaker_only"

        return {
            "accepted": False,
            "message": message,
            "enabled": self.enabled,
            "engine": self.engine,
            "runtime_available": status["runtime_available"],
            "queue_size": status["queue_size"],
            "volume": status["volume"],
            "camera_blocked_reason": "not_selected" if elevator is None else "",
            **capability,
        }

    def _cleanup_camera_audio_asset(self, asset_path: Optional[Path]):
        if not asset_path:
            return
        try:
            if asset_path.exists():
                asset_path.unlink()
            parent = asset_path.parent
            if parent.exists():
                parent.rmdir()
        except OSError:
            pass

    def _deliver_camera_audio(
        self,
        *,
        text: str,
        preset_key: str,
        elevator,
        capability: dict,
    ) -> dict:
        return self.camera_delivery_service.deliver_camera_audio(
            text=text,
            preset_key=preset_key,
            elevator=elevator,
            capability=capability,
        )

    def _deliver_camera_audio_impl(
        self,
        *,
        text: str,
        preset_key: str,
        elevator,
        capability: dict,
    ) -> dict:
        adapter_key = capability.get("camera_adapter_key", "")
        adapter = self._adapter_registry.get(adapter_key)
        result = {
            "accepted": False,
            "message": "camera_delivery_failed",
            "delivery_target": "none",
            "camera_delivery_attempted": True,
            "camera_delivery_message": "",
            "camera_delivery_backend": adapter_key,
            "tts_provider": self.tts_provider,
            "custom_tts_provider": self.custom_tts_provider,
            "tts_voice_id": self.custom_tts_voice_id if self.tts_provider == "custom_http" else "",
            "tts_render_status": "pending",
            "tts_render_message": "",
            "fallback_used": False,
            "fallback_message": "",
        }

        if not adapter:
            result["message"] = "camera_delivery_blocked"
            result["camera_delivery_status"] = "adapter_missing"
            result["camera_delivery_message"] = f"missing_adapter:{adapter_key}"
            return result

        asset_path: Optional[Path] = None
        try:
            rendered_path = self._camera_audio_renderer.render(text=text, preset_key=preset_key)
            asset_path = Path(rendered_path)
            result["tts_render_status"] = "rendered"
            result["tts_render_message"] = str(
                getattr(self._camera_audio_renderer, "last_render_message", "") or "local_rendered"
            )
        except Exception as exc:
            result["camera_delivery_status"] = "delivery_failed"
            result["camera_delivery_message"] = f"camera_audio_render_failed:{exc}"
            result["tts_render_status"] = "failed"
            result["tts_render_message"] = str(exc)
            return result

        connection = parse_rtsp_connection(
            getattr(elevator, "rtsp_url", ""),
            camera_ip=getattr(elevator, "camera_ip", ""),
            camera_port=getattr(elevator, "camera_port", 554),
        )

        try:
            with self._camera_delivery_lock:
                talkback_result = adapter.deliver(
                    TalkbackRequest(
                        connection=connection,
                        audio_path=asset_path,
                        preset_key=preset_key,
                        text=text,
                        vendor=str(capability.get("camera_vendor", "")),
                    )
                )
        except Exception as exc:
            talkback_result = {
                "accepted": False,
                "status": "delivery_failed",
                "message": f"camera_delivery_exception:{exc}",
                "delivery_backend": adapter_key,
            }
        finally:
            self._cleanup_camera_audio_asset(asset_path)

        if hasattr(talkback_result, "to_dict"):
            talkback_payload = talkback_result.to_dict()
        else:
            talkback_payload = dict(talkback_result or {})

        delivery_status = str(talkback_payload.get("status", "delivery_failed") or "delivery_failed")
        result["camera_delivery_status"] = delivery_status
        result["camera_delivery_message"] = str(talkback_payload.get("message", ""))
        result["camera_delivery_backend"] = str(talkback_payload.get("delivery_backend", adapter_key))

        if talkback_payload.get("accepted"):
            result["accepted"] = True
            result["message"] = "camera_delivered"
            result["delivery_target"] = "camera_speaker"
            return result

        if delivery_status in {"nvr_required", "cloud_only_blocked", "vendor_unknown", "device_audio_disabled"}:
            result["message"] = "camera_delivery_blocked"

        return result

    def speak(self, text: str, elevator=None, allow_local_fallback: bool = False) -> bool:
        if not text or not self.enabled or not self.is_runtime_available():
            return False
        if elevator is not None:
            result = self.play_test_message(
                text=text,
                synchronous=True,
                elevator=elevator,
                allow_local_fallback=allow_local_fallback,
            )
            return bool(result.get("accepted"))
        return self._enqueue_task({"text": text, "preset": ""})

    def speak_preset(self, preset_key: str, elevator=None, allow_local_fallback: bool = False) -> bool:
        if preset_key not in self.preset_messages:
            return False
        if elevator is not None:
            result = self.play_preset_result(
                preset_key,
                elevator=elevator,
                allow_local_fallback=allow_local_fallback,
            )
            return bool(result.get("accepted"))
        if not self.enabled or not self.is_runtime_available():
            return False
        return self._enqueue_task({"text": "", "preset": preset_key})

    def play_preset_result(
        self,
        preset_key: str,
        *,
        elevator=None,
        allow_local_fallback: bool = False,
    ) -> Dict[str, object]:
        if preset_key not in self.preset_messages:
            return {
                "accepted": False,
                "message": "preset_missing",
                "preset_key": preset_key,
                "text": "",
                "delivery_target": "none",
            }

        text = self.preset_messages[preset_key]
        result = self.play_test_message(
            text=text,
            synchronous=True,
            elevator=elevator,
            preset_key=preset_key,
            allow_local_fallback=allow_local_fallback,
        )
        result["preset_key"] = preset_key
        result["text"] = text
        return result

    def speak_trap_alarm(self, elevator=None) -> bool:
        return self.speak_preset("trap_warning", elevator=elevator)

    def speak_trap_reminder(self, elevator=None) -> bool:
        return self.speak_preset("trap_reminder", elevator=elevator)

    def speak_tip(self, elevator=None) -> bool:
        return self.speak_preset("trap_tip", elevator=elevator)

    def speak_door_block(self, elevator=None) -> bool:
        return self.speak_preset("door_block", elevator=elevator)

    def set_volume(self, volume: float):
        self._volume = max(0.0, min(1.0, volume))
        if self._tts_engine:
            try:
                self._tts_engine.setProperty("volume", self._volume)
            except Exception:
                pass

    def get_preset_messages(self) -> Dict[str, str]:
        return self.preset_messages.copy()

    def add_preset_message(self, key: str, text: str):
        self.preset_messages[key] = text

    def remove_preset_message(self, key: str) -> bool:
        if key in self.preset_messages:
            del self.preset_messages[key]
            return True
        return False

    def play_test_message(
        self,
        text: Optional[str] = None,
        synchronous: bool = True,
        elevator=None,
        preset_key: str = "",
        allow_local_fallback: bool = False,
        require_elevator: bool = False,
    ) -> Dict[str, object]:
        status = self.get_runtime_status()
        capability = self.describe_delivery_capability(elevator=elevator)
        result = {
            "accepted": False,
            "message": "",
            "enabled": self.enabled,
            "engine": self.engine,
            "runtime_available": status["runtime_available"],
            "queue_size": status["queue_size"],
            "player_started": False,
            "volume": status["volume"],
            "camera_delivery_attempted": False,
            "camera_delivery_message": "",
            "camera_delivery_backend": capability.get("camera_adapter_key", ""),
            "fallback_used": False,
            "fallback_message": "",
            **self._get_tts_render_status_snapshot(),
            **capability,
        }

        camera_status = str(capability.get("camera_delivery_status", "") or "")
        elevator_missing = require_elevator and elevator is None
        selected_camera_blocked = (
            elevator is not None
            and not capability.get("camera_delivery_supported")
            and camera_status in self.CAMERA_DELIVERY_BLOCKED_STATUSES
        )
        camera_blocked = elevator_missing or selected_camera_blocked

        if camera_blocked:
            result["message"] = "camera_delivery_blocked"
            result["delivery_target"] = "none"
            if elevator_missing:
                result["camera_blocked_reason"] = "not_selected"
            return result

        if not self.enabled:
            result["message"] = "voice_disabled"
            return result

        if not status["runtime_available"]:
            result["message"] = "voice_runtime_unavailable"
            return result

        final_text = text or self.preset_messages["test"]

        if elevator is not None:
            if capability.get("camera_delivery_supported"):
                camera_result = self._deliver_camera_audio(
                    text=final_text,
                    preset_key=preset_key,
                    elevator=elevator,
                    capability=capability,
                )
                result.update(camera_result)
                if result["accepted"]:
                    return result

                if allow_local_fallback:
                    local_accepted = self._execute_task({"text": final_text, "preset": ""})
                    result["fallback_used"] = bool(local_accepted)
                    result["fallback_message"] = "local_fallback_played" if local_accepted else "local_fallback_failed"
                    if local_accepted:
                        result["accepted"] = True
                        result["message"] = "fallback_local_played"
                        result["delivery_target"] = "local_speaker"
                    return result

                return result

            result["message"] = "camera_delivery_blocked"
            result["delivery_target"] = "none"
            return result

        task = {"text": final_text, "preset": ""}
        if synchronous:
            accepted = self._execute_task(task)
            result["accepted"] = accepted
            result["message"] = "played" if accepted else "voice_play_failed"
            result["queue_size"] = self._queue.qsize()
            result["delivery_target"] = "local_speaker" if accepted else "none"
            if self.tts_provider == "custom_http":
                render_message = str(getattr(self._camera_audio_renderer, "last_render_message", "") or "")
                if render_message:
                    result["tts_render_status"] = "rendered"
                    result["tts_render_message"] = render_message
                elif not accepted:
                    result["tts_render_status"] = "failed"
                    result["tts_render_message"] = "custom_http_play_failed"
            return result

        if not status["player_running"]:
            result["player_started"] = self.start()

        accepted = self.speak(task["text"])
        status = self.get_runtime_status()
        result["accepted"] = accepted
        result["message"] = "queued" if accepted else "voice_queue_failed"
        result["queue_size"] = status["queue_size"]
        result["runtime_available"] = status["runtime_available"]
        result["delivery_target"] = "local_speaker" if accepted else "none"
        return result

    def test(self):
        return self.play_test_message()
