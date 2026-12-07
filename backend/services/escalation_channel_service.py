"""Phase 2: Voice call & SMS emergency escalation channel service."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any, Callable

import httpx

from ..utils.secret_vault import SecretVault, is_encrypted_value, mask_secret


@dataclass
class EscalationConfig:
    enabled: bool = False
    timeout_seconds: float = 5.0
    voice_call_enabled: bool = False
    voice_call_provider: str = "custom_webhook"
    voice_call_webhook_url: str = ""
    voice_call_api_key: str = ""
    sms_enabled: bool = False
    sms_provider: str = "custom_webhook"
    sms_webhook_url: str = ""
    sms_api_key: str = ""
    default_recipients: list[str] = field(default_factory=list)


class EscalationChannelService:
    """Delivers phone/SMS emergency escalations with encrypted API secrets and history logging."""

    def __init__(self, runtime_root: Path | str, vault: SecretVault | None = None):
        self.runtime_root = Path(runtime_root)
        self.config_path = self.runtime_root / "data" / "escalation_config.json"
        self.history_path = self.runtime_root / "data" / "escalation_history.jsonl"
        self.vault = vault or SecretVault(self.runtime_root)
        self._lock = threading.Lock()

    def _read_raw(self) -> dict[str, Any]:
        if not self.config_path.is_file():
            return {}
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _get_config_unlocked(self, *, decrypt_secrets: bool = False) -> dict[str, Any]:
        raw = self._read_raw()
        cfg = asdict(EscalationConfig())
        for key in cfg.keys():
            if key in raw and raw[key] is not None:
                cfg[key] = raw[key]

        if not isinstance(cfg["default_recipients"], list):
            cfg["default_recipients"] = []

        for secret_field in ("voice_call_api_key", "sms_api_key"):
            stored = str(cfg.get(secret_field) or "")
            if decrypt_secrets:
                try:
                    cfg[secret_field] = self.vault.decrypt(stored)
                except ValueError:
                    cfg[secret_field] = ""
            else:
                cfg[f"{secret_field}_configured"] = bool(stored)
                cfg[secret_field] = mask_secret(stored) if stored else ""

        return cfg

    def get_config(self, *, decrypt_secrets: bool = False) -> dict[str, Any]:
        with self._lock:
            return self._get_config_unlocked(decrypt_secrets=decrypt_secrets)

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            existing = self._get_config_unlocked(decrypt_secrets=True)
            next_data = {k: existing[k] for k in EscalationConfig().__dict__.keys()}

            for key in next_data.keys():
                if key not in updates or updates[key] is None:
                    continue
                if key in ("voice_call_api_key", "sms_api_key"):
                    candidate = str(updates[key]).strip()
                    # Ignore masked placeholder updates so saving unrelated settings doesn't clobber keys
                    if not candidate or set(candidate) <= {"*"} or "***" in candidate:
                        continue
                    next_data[key] = self.vault.encrypt(candidate)
                elif key == "default_recipients":
                    if isinstance(updates[key], str):
                        next_data[key] = [p.strip() for p in updates[key].split(",") if p.strip()]
                    elif isinstance(updates[key], list):
                        next_data[key] = [str(p).strip() for p in updates[key] if str(p).strip()]
                elif key == "timeout_seconds":
                    next_data[key] = max(1.0, min(30.0, float(updates[key])))
                else:
                    next_data[key] = updates[key]

            # Ensure plain keys already present are encrypted on save
            for secret_field in ("voice_call_api_key", "sms_api_key"):
                val = str(next_data.get(secret_field) or "")
                if val and not is_encrypted_value(val):
                    next_data[secret_field] = self.vault.encrypt(val)

            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.config_path.parent,
                prefix=".esc-",
                suffix=".tmp",
                delete=False,
            ) as fh:
                json.dump(next_data, fh, ensure_ascii=False, indent=2)
                tmp_name = fh.name
            os.replace(tmp_name, self.config_path)
            return self._get_config_unlocked(decrypt_secrets=False)

    def _append_history(self, entry: dict[str, Any]) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        existing_lines: list[str] = []
        if self.history_path.is_file():
            try:
                existing_lines = [ln for ln in self.history_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            except OSError:
                existing_lines = []
        existing_lines.append(json.dumps(entry, ensure_ascii=False))
        if len(existing_lines) > 500:
            existing_lines = existing_lines[-500:]
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.history_path.parent,
            prefix=".hist-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            fh.write("\n".join(existing_lines) + "\n")
            tmp_name = fh.name
        os.replace(tmp_name, self.history_path)

    def list_history(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            if not self.history_path.is_file():
                return []
            lines = [ln.strip() for ln in self.history_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        items = []
        for ln in reversed(lines[-max(1, limit) :]):
            try:
                items.append(json.loads(ln))
            except json.JSONDecodeError:
                continue
        return items

    def dispatch_escalation(
        self,
        alarm_payload: dict[str, Any],
        *,
        channels: list[str] | None = None,
        recipients: list[str] | None = None,
        dry_run: bool = False,
        http_post: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        cfg = self.get_config(decrypt_secrets=True)
        target_recipients = [str(r).strip() for r in (recipients or cfg["default_recipients"]) if str(r).strip()]
        requested = set(channels or ["voice_call", "sms"])
        results: list[dict[str, Any]] = []

        if not cfg["enabled"] and not dry_run:
            return {"dispatched": False, "reason": "escalation_disabled", "channels": []}

        poster = http_post or (
            lambda url, headers, json, timeout: httpx.post(url, headers=headers, json=json, timeout=timeout)
        )

        def send_one(channel_name: str, enabled: bool, provider: str, url: str, api_key: str) -> dict[str, Any]:
            if not enabled:
                return {"channel": channel_name, "status": "skipped", "reason": "channel_disabled"}
            if not url:
                return {"channel": channel_name, "status": "skipped", "reason": "webhook_url_missing"}
            if not target_recipients:
                return {"channel": channel_name, "status": "skipped", "reason": "no_recipients"}

            body = {
                "channel": channel_name,
                "provider": provider,
                "recipients": target_recipients,
                "alarm": {
                    "id": alarm_payload.get("id", "test"),
                    "elevator_name": alarm_payload.get("elevator_name", "测试电梯"),
                    "alarm_type": alarm_payload.get("alarm_type", "trap"),
                    "message": alarm_payload.get("description", "电梯紧急告警升级通知，请立即处理。"),
                    "occurred_at": alarm_payload.get("occurred_at") or datetime.now().isoformat(timespec="seconds"),
                },
            }
            if dry_run:
                return {"channel": channel_name, "status": "dry_run_ok", "recipients": target_recipients}

            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
                headers["X-Api-Key"] = api_key
            try:
                resp = poster(url, headers=headers, json=body, timeout=cfg["timeout_seconds"])
                code = int(getattr(resp, "status_code", 200))
                return {
                    "channel": channel_name,
                    "status": "sent" if code < 400 else "failed",
                    "http_status": code,
                    "recipients": target_recipients,
                }
            except Exception as exc:
                return {
                    "channel": channel_name,
                    "status": "failed",
                    "error": str(exc),
                    "recipients": target_recipients,
                }

        if "voice_call" in requested:
            results.append(
                send_one(
                    "voice_call",
                    bool(cfg["voice_call_enabled"]),
                    cfg["voice_call_provider"],
                    cfg["voice_call_webhook_url"],
                    cfg["voice_call_api_key"],
                )
            )
        if "sms" in requested:
            results.append(
                send_one(
                    "sms",
                    bool(cfg["sms_enabled"]),
                    cfg["sms_provider"],
                    cfg["sms_webhook_url"],
                    cfg["sms_api_key"],
                )
            )

        record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "alarm_id": alarm_payload.get("id", "test"),
            "dry_run": dry_run,
            "results": results,
        }
        with self._lock:
            self._append_history(record)

        return {
            "dispatched": any(item["status"] in {"sent", "dry_run_ok"} for item in results),
            "timestamp": record["timestamp"],
            "channels": results,
        }


def process_overdue_alarm_escalations(
    alarm_service,
    escalation_service: EscalationChannelService,
    *,
    overdue_seconds: float = 60.0,
    now: datetime | None = None,
    http_post: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Scan pending high-severity alarms unclaimed past threshold and trigger escalation once."""
    if not alarm_service or not escalation_service:
        return []
    cfg = escalation_service.get_config()
    if not cfg.get("enabled"):
        return []

    current_dt = now or datetime.now()
    if hasattr(alarm_service, "get_alarms"):
        from ..models.alarm import AlarmStatus

        pending = alarm_service.get_alarms(status=AlarmStatus.PENDING, limit=1000) or []
    else:
        pending = alarm_service.get_pending_alarms() or []
    triggered_results: list[dict[str, Any]] = []

    for alarm in pending:
        atype = getattr(getattr(alarm, "alarm_type", None), "value", str(getattr(alarm, "alarm_type", "")))
        if atype not in {"trap", "ebike", "door_block"}:
            continue
        extra = getattr(alarm, "extra_data", None)
        if not isinstance(extra, dict):
            extra = {}
            alarm.extra_data = extra
        if extra.get("commercial_escalated_at"):
            continue
        occurred_at = getattr(alarm, "occurred_at", None)
        if not isinstance(occurred_at, datetime):
            continue
        elapsed = (current_dt - occurred_at).total_seconds()
        if elapsed < float(overdue_seconds):
            continue

        res = escalation_service.dispatch_escalation(
            {
                "id": getattr(alarm, "id", ""),
                "elevator_name": getattr(alarm, "elevator_name", ""),
                "alarm_type": atype,
                "description": getattr(alarm, "description", "") or "紧急告警超时未接单，请立即处置。",
                "occurred_at": occurred_at.isoformat(timespec="seconds"),
            },
            http_post=http_post,
        )
        if res.get("dispatched"):
            escalated_at = current_dt.isoformat(timespec="seconds")
            alarm_id = getattr(alarm, "id", "")
            latest = alarm_service.get_alarm(alarm_id) if hasattr(alarm_service, "get_alarm") else None
            target_alarm = latest or alarm
            target_extra = getattr(target_alarm, "extra_data", None)
            if not isinstance(target_extra, dict):
                target_extra = {}
                target_alarm.extra_data = target_extra
            target_extra["commercial_escalated_at"] = escalated_at
            repo = getattr(alarm_service, "alarm_repository", None)
            if repo is not None:
                repo.save(target_alarm)
            active_lock = getattr(alarm_service, "_alarms_lock", None)
            active_map = getattr(alarm_service, "_active_alarms", None)
            if isinstance(active_map, dict):
                if active_lock is not None:
                    with active_lock:
                        cached_alarm = active_map.get(alarm_id)
                        if cached_alarm is not None and isinstance(getattr(cached_alarm, "extra_data", None), dict):
                            cached_alarm.extra_data["commercial_escalated_at"] = escalated_at
                else:
                    cached_alarm = active_map.get(alarm_id)
                    if cached_alarm is not None and isinstance(getattr(cached_alarm, "extra_data", None), dict):
                        cached_alarm.extra_data["commercial_escalated_at"] = escalated_at
            triggered_results.append({"alarm_id": alarm_id, **res})

    return triggered_results
