"""Phase 2: Offline signed commercial License service (quota & feature gating)."""

from __future__ import annotations

import base64
from datetime import date, datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import uuid
from typing import Any


LICENSE_PREFIX = "ELV1."
LICENSE_SECRET_ENV = "ELEVATOR_LICENSE_SIGNING_SECRET"
DEFAULT_LICENSE_SIGNING_SECRET = "elevator-monitor-commercial-license-hmac-v1"
ALL_COMMERCIAL_FEATURES = (
    "multi_admin_rbac",
    "ebike_detection",
    "voice_sms_escalation",
    "onnx_accelerator",
    "host_watchdog",
    "storage_maintenance",
)


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def get_machine_id() -> str:
    """Stable host fingerprint for offline license binding."""
    raw = f"{platform.node()}|{platform.machine()}|{uuid.getnode()}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest().upper()
    return f"ELV-{digest[:4]}-{digest[4:8]}-{digest[8:12]}-{digest[12:16]}"


def _signing_key(secret: str | None = None) -> bytes:
    resolved = str(secret or os.environ.get(LICENSE_SECRET_ENV) or DEFAULT_LICENSE_SIGNING_SECRET)
    return hashlib.sha256(resolved.encode("utf-8")).digest()


def issue_license(
    *,
    customer_name: str,
    tier: str = "standard",
    max_elevators: int = 16,
    expires_at: str = "2099-12-31",
    machine_id: str = "*",
    features: list[str] | tuple[str, ...] = ALL_COMMERCIAL_FEATURES,
    secret: str | None = None,
) -> str:
    payload = {
        "v": 1,
        "customer_name": str(customer_name or "").strip() or "Licensed Customer",
        "tier": str(tier or "standard").strip(),
        "max_elevators": int(max_elevators),
        "expires_at": str(expires_at).strip(),
        "machine_id": str(machine_id or "*").strip(),
        "features": list(features),
        "issued_at": datetime.now().strftime("%Y-%m-%d"),
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    payload_b64 = _b64u_encode(payload_bytes)
    sig = hmac.new(_signing_key(secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = _b64u_encode(sig)
    return f"{LICENSE_PREFIX}{payload_b64}.{sig_b64}"


class LicenseService:
    """Verifies offline signed licenses and enforces commercial elevator quotas when activated."""

    def __init__(self, runtime_root: Path | str, *, signing_secret: str | None = None):
        self.runtime_root = Path(runtime_root)
        self.license_path = self.runtime_root / "data" / "license.key"
        self.signing_secret = signing_secret

    def verify_license_key(self, license_key: str, *, today: date | None = None) -> dict[str, Any]:
        machine_id = get_machine_id()
        token = str(license_key or "").strip()
        if not token.startswith(LICENSE_PREFIX) or "." not in token[len(LICENSE_PREFIX) :]:
            return {
                "valid": False,
                "status": "invalid_format",
                "machine_id": machine_id,
                "tier": "invalid",
                "max_elevators": 0,
                "features": [],
            }

        body = token[len(LICENSE_PREFIX) :]
        payload_b64, sig_b64 = body.split(".", 1)
        expected_sig = _b64u_encode(
            hmac.new(_signing_key(self.signing_secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig_b64, expected_sig):
            return {
                "valid": False,
                "status": "invalid_signature",
                "machine_id": machine_id,
                "tier": "invalid",
                "max_elevators": 0,
                "features": [],
            }

        try:
            payload = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
        except Exception:
            return {
                "valid": False,
                "status": "corrupted_payload",
                "machine_id": machine_id,
                "tier": "invalid",
                "max_elevators": 0,
                "features": [],
            }

        bound_machine = str(payload.get("machine_id") or "*").strip()
        if bound_machine != "*" and bound_machine != machine_id:
            return {
                "valid": False,
                "status": "machine_mismatch",
                "machine_id": machine_id,
                "bound_machine_id": bound_machine,
                "customer_name": payload.get("customer_name", ""),
                "tier": payload.get("tier", "standard"),
                "max_elevators": 0,
                "features": [],
            }

        expires_str = str(payload.get("expires_at") or "").strip()
        current_day = today or date.today()
        expired = False
        if expires_str:
            try:
                exp_day = date.fromisoformat(expires_str[:10])
                expired = exp_day < current_day
            except ValueError:
                expired = True

        if expired:
            return {
                "valid": False,
                "status": "expired",
                "machine_id": machine_id,
                "customer_name": payload.get("customer_name", ""),
                "tier": payload.get("tier", "standard"),
                "expires_at": expires_str,
                "max_elevators": 0,
                "features": [],
            }

        return {
            "valid": True,
            "status": "active",
            "machine_id": machine_id,
            "bound_machine_id": bound_machine,
            "customer_name": payload.get("customer_name", ""),
            "tier": payload.get("tier", "standard"),
            "max_elevators": max(1, int(payload.get("max_elevators", 16))),
            "expires_at": expires_str,
            "issued_at": payload.get("issued_at", ""),
            "features": list(payload.get("features") or []),
        }

    def get_status(self) -> dict[str, Any]:
        machine_id = get_machine_id()
        if not self.license_path.is_file():
            # Community / pilot default mode: non-blocking for backward compatibility until a commercial key is installed
            return {
                "licensed": False,
                "valid": True,
                "status": "community_trial",
                "machine_id": machine_id,
                "customer_name": "试点/开发未绑定授权",
                "tier": "community_trial",
                "max_elevators": None,
                "expires_at": None,
                "features": list(ALL_COMMERCIAL_FEATURES),
                "quota_enforced": False,
            }

        key_text = self.license_path.read_text(encoding="utf-8-sig").strip()
        verified = self.verify_license_key(key_text)
        verified["licensed"] = True
        verified["quota_enforced"] = True
        return verified

    def activate_license(self, license_key: str) -> dict[str, Any]:
        verified = self.verify_license_key(license_key)
        if not verified["valid"]:
            raise ValueError(verified["status"])
        self.license_path.parent.mkdir(parents=True, exist_ok=True)
        self.license_path.write_text(str(license_key).strip(), encoding="utf-8")
        return self.get_status()

    def check_elevator_quota(self, current_count: int) -> dict[str, Any]:
        status = self.get_status()
        if not status.get("quota_enforced"):
            return {"allowed": True, "reason": "community_trial", "limit": None, "current": current_count}
        if not status.get("valid"):
            return {"allowed": False, "reason": status.get("status", "license_invalid"), "limit": 0, "current": current_count}
        limit = int(status.get("max_elevators") or 0)
        allowed = current_count < limit
        return {
            "allowed": allowed,
            "reason": "within_quota" if allowed else "license_elevator_quota_exceeded",
            "limit": limit,
            "current": current_count,
        }

    def has_feature(self, feature_name: str) -> bool:
        status = self.get_status()
        if not status.get("quota_enforced"):
            return True
        return bool(status.get("valid")) and feature_name in set(status.get("features") or [])
