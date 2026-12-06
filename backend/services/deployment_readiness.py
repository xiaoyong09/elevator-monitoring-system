"""
Deployment readiness helpers.

Provides a non-destructive readiness summary for pilot deployment and field
testing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable
from urllib.parse import urlsplit


def _elevator_reference(elevator, *, target_route: str, capability: dict | None = None) -> dict:
    elevator_id = getattr(elevator, "id", "")
    return {
        "id": elevator_id,
        "name": getattr(elevator, "name", "") or elevator_id,
        "location": getattr(elevator, "location", ""),
        "target_route": target_route,
        "camera_vendor": (
            capability.get("camera_vendor", "")
            if capability
            else getattr(elevator, "camera_vendor", "")
        ),
        "camera_vendor_label": (
            capability.get("camera_vendor_label", "")
            if capability
            else ""
        ),
    }


def _make_check(
    key: str,
    status: str,
    summary: str,
    *,
    details: dict | None = None,
    suggested_actions: list[str] | None = None,
) -> dict:
    return {
        "key": key,
        "status": status,
        "summary": summary,
        "details": details or {},
        "suggested_actions": suggested_actions or [],
    }


def _missing_wechat_fields(config) -> list[str]:
    if not config:
        return ["config_unavailable"]

    missing = []
    required_pairs = [
        ("wechat_enabled", getattr(config, "wechat_enabled", False)),
        ("wechat_app_id", getattr(config, "wechat_app_id", "")),
        ("wechat_app_secret", getattr(config, "wechat_app_secret", "")),
        ("wechat_template_id_trap", getattr(config, "wechat_template_id_trap", "")),
        ("wechat_template_id_door_block", getattr(config, "wechat_template_id_door_block", "")),
    ]
    for field_name, value in required_pairs:
        if field_name == "wechat_enabled":
            if not value:
                missing.append(field_name)
        elif not value:
            missing.append(field_name)
    return missing


def _collect_elevator_inventory(elevator_service, voice_service) -> dict:
    elevators = elevator_service.get_all_elevators() if elevator_service else []
    summary = {
        "total": len(elevators),
        "missing_rtsp_count": 0,
        "missing_assignee_count": 0,
        "missing_calibration_count": 0,
        "vendor_unknown_count": 0,
        "audio_undeclared_count": 0,
    }
    blockers = {
        "missing_assignee": [],
        "missing_calibration": [],
        "vendor_unknown": [],
    }

    if not elevators:
        return {"summary": summary, "blockers": blockers}

    for elevator in elevators:
        elevator_id = getattr(elevator, "id", "")
        if not getattr(elevator, "rtsp_url", ""):
            summary["missing_rtsp_count"] += 1
        if not getattr(elevator, "assignee_id", ""):
            summary["missing_assignee_count"] += 1
            blockers["missing_assignee"].append(
                _elevator_reference(elevator, target_route="/elevators")
            )
        if not getattr(elevator, "last_calibration", None):
            summary["missing_calibration_count"] += 1
            blockers["missing_calibration"].append(
                _elevator_reference(
                    elevator,
                    target_route=f"/elevators/{elevator_id}/config" if elevator_id else "/elevators",
                )
            )

        if voice_service and getattr(elevator, "rtsp_url", ""):
            capability = voice_service.describe_delivery_capability(elevator=elevator)
            if capability.get("camera_vendor") == "unknown":
                summary["vendor_unknown_count"] += 1
                blockers["vendor_unknown"].append(
                    _elevator_reference(
                        elevator,
                        target_route=f"/elevators/{elevator_id}" if elevator_id else "/elevators",
                        capability=capability,
                    )
                )
            if capability.get("camera_declares_audio") is False:
                summary["audio_undeclared_count"] += 1

    return {"summary": summary, "blockers": blockers}


def _summarize_elevators(elevator_service, voice_service) -> dict:
    return _collect_elevator_inventory(elevator_service, voice_service)["summary"]


def _make_release_blocker_item(
    *,
    key: str,
    label: str,
    message: str,
    action_label: str,
    action_route: str,
    affected_elevators: list[dict],
) -> dict:
    return {
        "key": key,
        "label": label,
        "count": len(affected_elevators),
        "tone": "red",
        "message": message,
        "affected_elevators": affected_elevators,
        "action": {
            "label": action_label,
            "route": action_route,
        },
    }


def _build_release_blocker_card(elevator_inventory: dict) -> dict:
    blockers = elevator_inventory.get("blockers", {})
    missing_assignees = blockers.get("missing_assignee", [])
    missing_calibrations = blockers.get("missing_calibration", [])
    vendor_unknown = blockers.get("vendor_unknown", [])

    items = []
    if missing_assignees:
        items.append(
            _make_release_blocker_item(
                key="missing_assignee",
                label="缺失责任人",
                message="这些电梯还不能形成工单派发和现场响应闭环。",
                action_label="去设备管理绑定",
                action_route="/elevators",
                affected_elevators=missing_assignees,
            )
        )
    if missing_calibrations:
        first_route = missing_calibrations[0].get("target_route", "/elevators")
        items.append(
            _make_release_blocker_item(
                key="missing_calibration",
                label="缺失自动校准",
                message="这些电梯还没有形成现场阈值和门状态基线。",
                action_label="打开首台校准",
                action_route=first_route,
                affected_elevators=missing_calibrations,
            )
        )
    if vendor_unknown:
        first_route = vendor_unknown[0].get("target_route", "/elevators")
        items.append(
            _make_release_blocker_item(
                key="vendor_unknown",
                label="厂商未识别",
                message="这些摄像机厂商未确认，语音外放和协议分流不能作为交付承诺。",
                action_label="补厂商信息",
                action_route=first_route,
                affected_elevators=vendor_unknown,
            )
        )

    blocking_count = sum(item["count"] for item in items)
    if blocking_count:
        return {
            "ready": False,
            "status": "blocked",
            "title": f"发布阻断：{len(items)} 类现场缺口",
            "summary": "、".join(f"{item['label']} {item['count']} 台" for item in items),
            "blocking_count": blocking_count,
            "issue_count": len(items),
            "items": items,
            "primary_action": {
                "label": "打开设备管理",
                "route": "/elevators",
            },
        }

    return {
        "ready": True,
        "status": "ready",
        "title": "发布阻断已清空",
        "summary": "责任人、自动校准和摄像机厂商三类现场阻断项均已完成。",
        "blocking_count": 0,
        "issue_count": 0,
        "items": [],
        "primary_action": {
            "label": "查看设备台账",
            "route": "/elevators",
        },
    }


def _summarize_voice_delivery(elevator_service, voice_service) -> dict:
    summary = {
        "evaluated_count": 0,
        "not_applicable_count": 0,
        "supported_count": 0,
        "vendor_unknown_count": 0,
        "device_audio_disabled_count": 0,
        "adapter_missing_count": 0,
        "cloud_only_blocked_count": 0,
        "nvr_required_count": 0,
        "unknown_status_count": 0,
        "affected_elevators": [],
    }

    if not elevator_service or not voice_service:
        return summary

    status_key_map = {
        "vendor_unknown": "vendor_unknown_count",
        "device_audio_disabled": "device_audio_disabled_count",
        "adapter_missing": "adapter_missing_count",
        "cloud_only_blocked": "cloud_only_blocked_count",
        "nvr_required": "nvr_required_count",
    }

    elevators = elevator_service.get_all_elevators()
    for elevator in elevators:
        if not getattr(elevator, "rtsp_url", ""):
            summary["not_applicable_count"] += 1
            continue

        summary["evaluated_count"] += 1
        capability = voice_service.describe_delivery_capability(elevator=elevator)
        delivery_status = str(capability.get("camera_delivery_status", "") or "")
        summary_key = status_key_map.get(delivery_status)

        if capability.get("camera_delivery_supported"):
            summary["supported_count"] += 1
            continue

        if summary_key:
            summary[summary_key] += 1
        else:
            summary["unknown_status_count"] += 1

        if len(summary["affected_elevators"]) < 10:
            summary["affected_elevators"].append(
                {
                    "id": getattr(elevator, "id", ""),
                    "name": getattr(elevator, "name", ""),
                    "vendor": capability.get("camera_vendor", ""),
                    "vendor_label": capability.get("camera_vendor_label", ""),
                    "status": delivery_status,
                }
            )

    return summary


def _missing_field_docs(field_docs: Dict[str, Path]) -> list[str]:
    missing = []
    for key, path in field_docs.items():
        if not Path(path).exists():
            missing.append(key)
    return missing


def _is_cloud_or_external_stream(url: str) -> bool:
    normalized = str(url or "").strip().lower()
    if not normalized:
        return False

    parsed = urlsplit(normalized)
    scheme = parsed.scheme
    host = parsed.hostname or ""
    if scheme == "rtsp":
        return False
    if scheme == "ezopen":
        return True
    if "open.ys7.com" in host or "ys7" in host:
        return True
    if scheme in {"http", "https"}:
        return True
    return bool(scheme)


def _summarize_offline_external_dependencies(system_config, elevator_service) -> dict:
    summary = {
        "custom_http_tts_enabled": False,
        "gtts_enabled": False,
        "wechat_enabled": False,
        "push_webhook_enabled": False,
        "cloud_or_external_stream_count": 0,
        "affected_elevators": [],
        "risk_keys": [],
    }

    if system_config:
        tts_enabled = bool(getattr(system_config, "tts_enabled", False))
        tts_provider = str(getattr(system_config, "tts_provider", "") or "").strip().lower()
        tts_engine = str(getattr(system_config, "tts_engine", "") or "").strip().lower()
        custom_endpoint = str(getattr(system_config, "custom_tts_endpoint", "") or "").strip()

        summary["custom_http_tts_enabled"] = bool(
            tts_enabled and (tts_provider == "custom_http" or custom_endpoint)
        )
        summary["gtts_enabled"] = bool(tts_enabled and tts_engine == "gtts")
        summary["wechat_enabled"] = bool(getattr(system_config, "wechat_enabled", False))
        summary["push_webhook_enabled"] = bool(
            getattr(system_config, "push_enabled", False)
            and str(getattr(system_config, "push_webhook", "") or "").strip()
        )

    if elevator_service:
        for elevator in elevator_service.get_all_elevators():
            rtsp_url = str(getattr(elevator, "rtsp_url", "") or "")
            if not _is_cloud_or_external_stream(rtsp_url):
                continue
            summary["cloud_or_external_stream_count"] += 1
            if len(summary["affected_elevators"]) < 10:
                summary["affected_elevators"].append(
                    {
                        "id": getattr(elevator, "id", ""),
                        "name": getattr(elevator, "name", ""),
                        "stream_scheme": urlsplit(rtsp_url).scheme,
                    }
                )

    risk_keys = [
        key
        for key in (
            "custom_http_tts_enabled",
            "gtts_enabled",
            "wechat_enabled",
            "push_webhook_enabled",
        )
        if summary[key]
    ]
    if summary["cloud_or_external_stream_count"]:
        risk_keys.append("cloud_or_external_stream_count")
    summary["risk_keys"] = risk_keys
    return summary


def _overall_status(checks: Iterable[dict]) -> str:
    statuses = {item["status"] for item in checks}
    if "fail" in statuses:
        return "fail"
    if "warn" in statuses:
        return "warn"
    return "pass"


def build_deployment_readiness(
    *,
    system_config,
    voice_service,
    elevator_service,
    frontend_dist: Path,
    field_docs: Dict[str, Path],
) -> dict:
    checks: list[dict] = []
    from .running_readiness import running_readiness
    running_inventory = []
    for elevator in elevator_service.get_all_elevators() if elevator_service else []:
        running_inventory.append(dict(id=getattr(elevator, 'id', ''), **running_readiness(elevator)))
    if running_inventory:
        checks.append(_make_check('running_evidence', 'warn',
            '纯视频运行证据须单独验收；楼层区域变化不是数字OCR，未确认运行不等于静止',
            details=dict(devices=running_inventory, digit_ocr_implemented=False, rust_engine_required=False),
            suggested_actions=['先检查楼层显示原图清晰度和ROI，再补真实运行有乘客负例；未通过前保持单路受控试点。']))

    frontend_index = Path(frontend_dist) / "index.html"
    if frontend_index.exists():
        checks.append(
            _make_check(
                "frontend_build",
                "pass",
                "frontend build artifacts are present",
                details={"index_html": str(frontend_index)},
            )
        )
    else:
        checks.append(
            _make_check(
                "frontend_build",
                "fail",
                f"frontend dist index.html is missing: {frontend_index}",
                suggested_actions=["Run deploy\\windows\\build_frontend.bat before field testing."],
            )
        )

    auth_enabled = bool(getattr(system_config, "auth_enabled", False)) if system_config else False
    operator_token = str(getattr(system_config, "operator_token", "") or "").strip() if system_config else ""
    if auth_enabled and not operator_token:
        checks.append(
            _make_check(
                "write_access",
                "fail",
                "write protection is enabled but operator token is missing",
                suggested_actions=[
                    "Set a non-empty operator token in system config before deployment testing.",
                ],
            )
        )
    elif auth_enabled:
        checks.append(
            _make_check(
                "write_access",
                "pass",
                "write protection is enabled and operator token is configured",
            )
        )
    else:
        checks.append(
            _make_check(
                "write_access",
                "fail",
                "write protection is disabled; field release is blocked",
                suggested_actions=[
                    "Enable write protection and set a non-empty operator token before handing the build to field staff.",
                ],
            )
        )

    voice_enabled = bool(getattr(system_config, "enable_voice", False))
    voice_runtime = voice_service.get_runtime_status() if voice_service else {"runtime_available": False}
    if voice_enabled and not voice_runtime.get("runtime_available", False):
        checks.append(
            _make_check(
                "voice_runtime",
                "warn",
                "voice runtime is unavailable on this machine while voice broadcast is enabled",
                details=voice_runtime,
                suggested_actions=["Run the voice test and verify local audio/runtime dependencies before field deployment."],
            )
        )
    else:
        checks.append(
            _make_check(
                "voice_runtime",
                "pass",
                "voice runtime state is acceptable for current config",
                details=voice_runtime,
            )
        )

    voice_delivery = _summarize_voice_delivery(elevator_service, voice_service)
    voice_delivery_issue_total = sum(
        voice_delivery[key]
        for key in (
            "vendor_unknown_count",
            "device_audio_disabled_count",
            "adapter_missing_count",
            "cloud_only_blocked_count",
            "nvr_required_count",
            "unknown_status_count",
        )
    )
    if not voice_enabled:
        if voice_delivery["vendor_unknown_count"]:
            checks.append(
                _make_check(
                    "voice_delivery",
                    "warn",
                    (
                        "voice broadcast is disabled, but "
                        f"{voice_delivery['vendor_unknown_count']} elevator(s) have unknown camera vendor"
                    ),
                    details=voice_delivery,
                    suggested_actions=[
                        "Fill in camera vendor/model metadata before field handoff, even if voice broadcast stays disabled.",
                        "Do not use local-PC speaker tests as camera-side playback evidence.",
                        "Do not promise camera-side playback or talkback until vendor identity and route support are verified.",
                    ],
                )
            )
        else:
            checks.append(
                _make_check(
                    "voice_delivery",
                    "pass",
                    "voice broadcast is disabled; camera-side talkback is not required for this deployment",
                    details=voice_delivery,
                )
            )
    elif not voice_service:
        checks.append(
            _make_check(
                "voice_delivery",
                "warn",
                "voice broadcast is enabled but the voice service is unavailable for delivery-capability checks",
                details=voice_delivery,
                suggested_actions=[
                    "Start the backend normally and re-run deployment preflight on the target machine.",
                ],
            )
        )
    elif voice_delivery["evaluated_count"] == 0:
        checks.append(
            _make_check(
                "voice_delivery",
                "warn",
                "voice broadcast is enabled but there is no RTSP-configured elevator to evaluate camera delivery",
                details=voice_delivery,
                suggested_actions=[
                    "Configure at least one live elevator with RTSP, vendor hints, and audio capability before field voice checks.",
                    "Do not treat the settings-page voice test as camera speaker playback until a camera delivery route is verified.",
                ],
            )
        )
    elif voice_delivery_issue_total:
        issue_bits = []
        if voice_delivery["adapter_missing_count"]:
            issue_bits.append(f"{voice_delivery['adapter_missing_count']} elevator(s) still need a vendor talkback adapter")
        if voice_delivery["cloud_only_blocked_count"]:
            issue_bits.append(f"{voice_delivery['cloud_only_blocked_count']} elevator(s) require cloud talkback integration")
        if voice_delivery["nvr_required_count"]:
            issue_bits.append(f"{voice_delivery['nvr_required_count']} elevator(s) still require NVR or vendor SDK talkback")
        if voice_delivery["device_audio_disabled_count"]:
            issue_bits.append(f"{voice_delivery['device_audio_disabled_count']} elevator(s) do not declare audio input")
        if voice_delivery["vendor_unknown_count"]:
            issue_bits.append(f"{voice_delivery['vendor_unknown_count']} elevator(s) have unknown camera vendor")
        if voice_delivery["unknown_status_count"]:
            issue_bits.append(f"{voice_delivery['unknown_status_count']} elevator(s) returned an unknown delivery status")

        checks.append(
            _make_check(
                "voice_delivery",
                "warn",
                "camera-side voice delivery is not ready for configured elevators: " + "; ".join(issue_bits),
                details=voice_delivery,
                suggested_actions=[
                    "Treat the current voice test as a local-PC speaker test only; do not promise camera-side playback on site.",
                    "For Hikvision, Dahua, and Ezviz devices, deliver the corresponding talkback adapter or mark camera voice broadcast unsupported in this round.",
                    "Fill in camera vendor/audio metadata before repeating field voice tests.",
                ],
            )
        )
    else:
        checks.append(
            _make_check(
                "voice_delivery",
                "pass",
                "camera-side voice delivery metadata looks ready for the configured elevators",
                details=voice_delivery,
            )
        )

    wechat_enabled = bool(getattr(system_config, "wechat_enabled", False)) if system_config else False
    wechat_missing_fields = _missing_wechat_fields(system_config)
    if wechat_enabled and wechat_missing_fields:
        checks.append(
            _make_check(
                "wechat_delivery",
                "warn",
                "WeChat delivery is enabled but configuration is incomplete",
                details={"missing_fields": wechat_missing_fields},
                suggested_actions=["Complete WeChat credentials and template IDs before validating message push."],
            )
        )
    else:
        checks.append(
            _make_check(
                "wechat_delivery",
                "pass",
                "WeChat delivery state is acceptable for current config",
                details={"missing_fields": wechat_missing_fields if wechat_enabled else []},
            )
        )

    offline_external = _summarize_offline_external_dependencies(system_config, elevator_service)
    if offline_external["risk_keys"]:
        checks.append(
            _make_check(
                "offline_external_dependencies",
                "warn",
                "optional online integrations or non-direct stream URLs are configured; they may be unavailable offline",
                details=offline_external,
                suggested_actions=[
                    "For offline field use, keep TTS provider local and avoid gTTS/custom HTTP TTS.",
                    "Keep WeChat and generic webhook push disabled unless the target site has verified internet access.",
                    "Use direct LAN rtsp:// camera URLs instead of ezopen:// or vendor cloud URLs.",
                ],
            )
        )
    else:
        checks.append(
            _make_check(
                "offline_external_dependencies",
                "pass",
                "offline mode has no configured public-network dependency for core startup",
                details=offline_external,
            )
        )

    missing_docs = _missing_field_docs(field_docs)
    if missing_docs:
        checks.append(
            _make_check(
                "field_docs",
                "warn",
                "some field delivery documents are missing",
                details={"missing_docs": missing_docs},
                suggested_actions=["Rebuild or restore the missing field documents before handoff."],
            )
        )
    else:
        checks.append(
            _make_check(
                "field_docs",
                "pass",
                "field delivery documents are available",
            )
        )

    elevator_inventory = _collect_elevator_inventory(elevator_service, voice_service)
    elevator_summary = elevator_inventory["summary"]
    if elevator_summary["total"] == 0:
        checks.append(
            _make_check(
                "elevator_inventory",
                "warn",
                "no elevators are configured yet",
                details=elevator_summary,
                suggested_actions=["Create at least one elevator entry before live site testing."],
            )
        )
    else:
        blocking_inventory_fields = [
            key
            for key in (
                "missing_assignee_count",
                "missing_calibration_count",
                "vendor_unknown_count",
            )
            if elevator_summary[key] > 0
        ]
        warning_inventory_fields = [
            key
            for key in (
                "missing_rtsp_count",
                "audio_undeclared_count",
            )
            if elevator_summary[key] > 0
        ]

        if blocking_inventory_fields:
            checks.append(
                _make_check(
                    "elevator_inventory",
                    "fail",
                    "field release is blocked by incomplete elevator ownership, calibration, or vendor metadata",
                    details={
                        **elevator_summary,
                        "blocking_fields": blocking_inventory_fields,
                        "warning_fields": warning_inventory_fields,
                    },
                    suggested_actions=[
                        "Assign a responsible assignee to every elevator before deployment testing.",
                        "Run calibration for every target elevator and confirm the saved calibration snapshot.",
                        "Identify camera vendor/model metadata for every RTSP-configured elevator before field handoff.",
                    ],
                )
            )
        elif warning_inventory_fields:
            checks.append(
                _make_check(
                    "elevator_inventory",
                    "warn",
                    "existing elevator configuration still has high-risk field gaps",
                    details={
                        **elevator_summary,
                        "blocking_fields": blocking_inventory_fields,
                        "warning_fields": warning_inventory_fields,
                    },
                    suggested_actions=[
                        "Fill in missing RTSP URLs before live video testing.",
                        "Confirm camera audio capability before promising voice broadcast.",
                    ],
                )
            )
        else:
            checks.append(
                _make_check(
                    "elevator_inventory",
                    "pass",
                    "existing elevator configuration passed the preflight summary",
                    details=elevator_summary,
                )
            )

    overall_status = _overall_status(checks)
    return {
        "overall_status": overall_status,
        "blocking_count": sum(1 for item in checks if item["status"] == "fail"),
        "warning_count": sum(1 for item in checks if item["status"] == "warn"),
        "pass_count": sum(1 for item in checks if item["status"] == "pass"),
        "checks": checks,
        "elevator_summary": elevator_summary,
        "release_blocker_card": _build_release_blocker_card(elevator_inventory),
        'running_readiness': running_inventory,
    }
