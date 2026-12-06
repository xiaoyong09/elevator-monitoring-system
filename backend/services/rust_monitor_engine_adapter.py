"""Rust monitor engine self-check adapter."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Callable, Optional
from urllib.parse import urlsplit


class RustMonitorEngineAdapter:
    """Runs the Rust monitor engine self-check without owning camera runtime."""

    def __init__(
        self,
        binary_path: Optional[Path | str] = None,
        *,
        runner: Optional[Callable] = None,
        timeout_seconds: float = 2.0,
        cache_ttl_seconds: float = 30.0,
    ):
        self.binary_path = Path(binary_path) if binary_path else resolve_rust_engine_binary()
        self._runner = runner or subprocess.run
        self._uses_default_runner = runner is None
        self.timeout_seconds = float(timeout_seconds)
        self.cache_ttl_seconds = float(cache_ttl_seconds)
        self._cached_status: Optional[dict] = None
        self._cached_at: float = 0.0
        self._cached_channels_key: str = "[]"

    @classmethod
    def from_system_config(cls, system_config=None) -> "RustMonitorEngineAdapter":
        return cls(binary_path=resolve_rust_engine_binary(system_config))

    def self_check(self, *, force: bool = False, channels: Optional[list[dict]] = None) -> dict:
        channel_contracts = normalize_rust_channel_contracts(channels)
        channels_key = json.dumps(channel_contracts, ensure_ascii=False, sort_keys=True)
        now = time.monotonic()
        if (
            not force
            and self._cached_status is not None
            and self._cached_channels_key == channels_key
            and self.cache_ttl_seconds > 0
            and now - self._cached_at < self.cache_ttl_seconds
        ):
            return copy.deepcopy(self._cached_status)

        status = self._run_self_check(channel_contracts)
        self._cached_status = copy.deepcopy(status)
        self._cached_at = now
        self._cached_channels_key = channels_key
        return status

    def _run_self_check(self, channels: Optional[list[dict]] = None) -> dict:
        if self._uses_default_runner and not _binary_path_can_run(self.binary_path):
            return _missing_binary_status(self.binary_path)

        command = [str(self.binary_path), "self-check"]
        if channels:
            command.extend(["--channels-json", json.dumps(channels, ensure_ascii=False)])
        try:
            completed = self._runner(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout_seconds,
            )
        except FileNotFoundError:
            return _missing_binary_status(self.binary_path)
        except subprocess.TimeoutExpired:
            return _unavailable_status(
                binary_path=self.binary_path,
                health_label="超时",
                summary="Rust 监控引擎自检超时",
                detail=f"自检超过 {self.timeout_seconds:.1f} 秒未返回",
            )
        except Exception as exc:
            return _unavailable_status(
                binary_path=self.binary_path,
                health_label="异常",
                summary="Rust 监控引擎自检异常",
                detail=str(exc),
            )

        stdout = str(getattr(completed, "stdout", "") or "").strip()
        stderr = str(getattr(completed, "stderr", "") or "").strip()
        returncode = int(getattr(completed, "returncode", 0) or 0)

        if returncode != 0:
            return _unavailable_status(
                binary_path=self.binary_path,
                health_label="异常",
                summary="Rust 监控引擎自检失败",
                detail=stderr or f"进程退出码 {returncode}",
            )

        try:
            snapshot = json.loads(stdout)
        except json.JSONDecodeError:
            return _unavailable_status(
                binary_path=self.binary_path,
                health_label="异常",
                summary="Rust 监控引擎自检输出无法解析",
                detail=stdout[:500],
            )

        if not isinstance(snapshot, dict):
            return _unavailable_status(
                binary_path=self.binary_path,
                health_label="异常",
                summary="Rust 监控引擎自检输出格式不正确",
                detail="自检输出不是对象结构",
            )

        snapshot = _attach_channel_readiness(snapshot, channels or [])
        health_label = _localize_rust_status(snapshot.get("status"))
        summary = "Rust 监控引擎自检通过" if health_label == "就绪" else "Rust 监控引擎已响应，状态待确认"
        return {
            "available": True,
            "health_label": health_label,
            "summary": summary,
            "binary_path": str(self.binary_path),
            "snapshot": snapshot,
            "suggested_actions": [],
        }


def resolve_rust_engine_binary(system_config=None) -> Path:
    configured = str(getattr(system_config, "rust_monitor_engine_path", "") or "").strip()
    if configured:
        return Path(configured)

    env_path = str(os.environ.get("ELEVATOR_MONITOR_RUST_ENGINE", "") or "").strip()
    if env_path:
        return Path(env_path)

    project_root = Path(__file__).resolve().parents[2]
    candidates: list[Path] = []
    target_root = str(
        os.environ.get("ELEVATOR_MONITOR_RUST_TARGET_DIR")
        or os.environ.get("CARGO_TARGET_DIR")
        or ""
    ).strip()
    if target_root:
        target = Path(target_root)
        candidates.extend(
            [
                target / "release" / _engine_binary_name(),
                target / "debug" / _engine_binary_name(),
            ]
        )

    crate_target = project_root / "rust" / "monitor-engine" / "target"
    candidates.extend(
        [
            crate_target / "release" / _engine_binary_name(),
            crate_target / "debug" / _engine_binary_name(),
        ]
    )

    for candidate in candidates:
        if candidate.exists():
            return candidate

    return candidates[0] if candidates else Path(_engine_binary_name())


def normalize_rust_channel_contracts(channels: Optional[list[dict]]) -> list[dict]:
    contracts: list[dict] = []
    for raw_channel in channels or []:
        channel = _read_channel_mapping(raw_channel)
        elevator_id = str(channel.get("elevator_id") or channel.get("id") or "").strip()
        rtsp_url = str(channel.get("rtsp_url") or channel.get("rtspUrl") or "").strip()
        if not elevator_id or not rtsp_url:
            continue

        elevator_name = str(
            channel.get("elevator_name") or channel.get("elevatorName") or channel.get("name") or elevator_id
        ).strip()
        contracts.append(
            {
                "elevator_id": elevator_id,
                "elevator_name": elevator_name or elevator_id,
                "rtsp_url": rtsp_url,
                "process_interval_ms": _read_positive_int(
                    channel,
                    ("process_interval_ms", "processIntervalMs"),
                    default=100,
                ),
                "frame_skip": _read_non_negative_int(
                    channel,
                    ("frame_skip", "frameSkip"),
                    default=0,
                ),
            }
        )
    return contracts


def _read_channel_mapping(raw_channel: Any) -> dict:
    if isinstance(raw_channel, dict):
        return raw_channel
    return {
        "id": getattr(raw_channel, "id", ""),
        "name": getattr(raw_channel, "name", ""),
        "rtsp_url": getattr(raw_channel, "rtsp_url", ""),
        "process_interval_ms": getattr(raw_channel, "process_interval_ms", None),
        "frame_skip": getattr(raw_channel, "frame_skip", None),
    }


def _read_positive_int(channel: dict, keys: tuple[str, ...], *, default: int) -> int:
    for key in keys:
        if key not in channel:
            continue
        try:
            value = int(channel[key])
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return default


def _read_non_negative_int(channel: dict, keys: tuple[str, ...], *, default: int) -> int:
    for key in keys:
        if key not in channel:
            continue
        try:
            value = int(channel[key])
        except (TypeError, ValueError):
            continue
        if value >= 0:
            return value
    return default


def _attach_channel_readiness(snapshot: dict, channels: list[dict]) -> dict:
    channel_context = {
        str(channel.get("elevator_id") or "").strip(): channel
        for channel in channels
        if str(channel.get("elevator_id") or "").strip()
    }
    raw_channels = snapshot.get("channels")
    if not isinstance(raw_channels, list):
        return snapshot

    enriched_channels: list[Any] = []
    for raw_channel in raw_channels:
        if not isinstance(raw_channel, dict):
            enriched_channels.append(raw_channel)
            continue

        enriched = dict(raw_channel)
        elevator_id = str(enriched.get("elevator_id") or "").strip()
        contract = channel_context.get(elevator_id) or {}
        stream_url = str(contract.get("rtsp_url") or "").strip()
        scheme = urlsplit(stream_url).scheme.lower()
        review = _build_channel_readiness_review(scheme)
        enriched.update(review)
        enriched_channels.append(enriched)

    snapshot["channels"] = enriched_channels
    return snapshot


def _build_channel_readiness_review(stream_scheme: str) -> dict:
    scheme = (stream_scheme or "").strip().lower()
    if scheme == "rtsp":
        return {
            "stream_scheme": scheme,
            "stream_kind": "direct_rtsp",
            "stream_runtime_support": True,
            "readiness_label": "可进入取流验证",
            "readiness_tone": "green",
            "next_action": "下一步可进行取流试跑",
        }

    if scheme == "ezopen":
        return {
            "stream_scheme": scheme,
            "stream_kind": "vendor_cloud",
            "stream_runtime_support": False,
            "readiness_label": "需改为本地直连",
            "readiness_tone": "warning",
            "next_action": "先改为摄像头可直连的视频流地址",
        }

    return {
        "stream_scheme": scheme,
        "stream_kind": "unsupported_scheme" if scheme else "missing",
        "stream_runtime_support": False,
        "readiness_label": "地址需确认",
        "readiness_tone": "warning",
        "next_action": "确认视频流地址是否为本机可直连地址",
    }


def _engine_binary_name() -> str:
    return "monitor-engine.exe" if os.name == "nt" else "monitor-engine"


def _binary_path_can_run(binary_path: Path) -> bool:
    if binary_path.is_absolute() or str(binary_path.parent) not in ("", "."):
        return binary_path.exists()
    return True


def _localize_rust_status(status_value) -> str:
    status = str(status_value or "").strip().lower()
    if status == "ready":
        return "就绪"
    return "待确认"


def _missing_binary_status(binary_path: Path) -> dict:
    return _unavailable_status(
        binary_path=binary_path,
        health_label="未接入",
        summary="Rust 监控引擎未找到",
        detail="未找到 monitor-engine 自检程序",
    )


def _unavailable_status(*, binary_path: Path, health_label: str, summary: str, detail: str) -> dict:
    return {
        "available": False,
        "health_label": health_label,
        "summary": summary,
        "binary_path": str(binary_path),
        "detail": detail,
        "snapshot": None,
        "suggested_actions": [
            "先在 rust/monitor-engine 目录构建 monitor-engine 自检程序",
            "或设置 ELEVATOR_MONITOR_RUST_ENGINE 指向 monitor-engine 可执行文件",
        ],
    }
