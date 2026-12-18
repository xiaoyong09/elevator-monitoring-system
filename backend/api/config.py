"""
System configuration API routes.
"""

from datetime import datetime
import os
from pathlib import Path
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from ..runtime_context import get_runtime_optional, set_runtime_component
from ..services.audit_service import append_audit_event, summarize_config_changes
from ..services.auth_service import require_write_access, set_auth_config
from ..services.live_preview_service import (
    normalize_live_preview_idle_timeout,
    normalize_live_preview_max_width,
    normalize_live_preview_quality,
    normalize_live_preview_target_fps,
)
from ..services.rust_monitor_engine_adapter import RustMonitorEngineAdapter
from ..services.stream_probe_service import StreamProbeService
from ..services.voice_service import VoiceService


router = APIRouter(prefix="/api/config", tags=["系统配置"])

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "system.json"
CONFIG_PATH = _DEFAULT_CONFIG_PATH


def get_config(request: Request | None = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.system_config is not None:
        return runtime.system_config
    return None


def set_config(config, config_path: Path | str | None = None):
    global CONFIG_PATH

    runtime = set_runtime_component("system_config", config)
    if config_path is not None:
        resolved = Path(config_path).resolve()
        CONFIG_PATH = resolved
        runtime.config_path = resolved
        if config is not None:
            setattr(config, "_config_path", resolved)
    elif config is not None:
        existing_path = getattr(config, "_config_path", None)
        if existing_path:
            CONFIG_PATH = Path(existing_path).resolve()
            runtime.config_path = CONFIG_PATH
        else:
            runtime.config_path = None
    else:
        runtime.config_path = None

    set_auth_config(config)


class SystemConfigResponse(BaseModel):
    host: str
    port: int
    debug: bool
    cors_origins: str
    auth_enabled: bool
    enable_voice: bool
    enable_push: bool
    wechat_enabled: bool
    wechat_app_id: str
    wechat_app_secret: str
    wechat_template_id_trap: str
    wechat_template_id_door_block: str
    alarm_cooldown: int
    work_order_auto_reminder_enabled: bool
    work_order_auto_reminder_interval_seconds: int
    work_order_auto_reminder_quiet_hours_start: str
    work_order_auto_reminder_quiet_hours_end: str
    tts_enabled: bool
    tts_engine: str
    voice_volume: float
    tts_provider: str
    custom_tts_provider: str
    custom_tts_endpoint: str
    custom_tts_api_key: str
    custom_tts_api_key_configured: bool
    custom_tts_voice_id: str
    custom_tts_format: str
    custom_tts_speed: float
    voice_preset_messages: dict[str, str]
    log_level: str
    default_suspect_threshold: int
    default_tip_time: int
    default_door_block_time: int
    default_door_stable_time: int
    default_door_variance: float
    default_flow_threshold: float
    live_preview_enabled: bool
    live_preview_target_fps: int
    live_preview_max_width: int
    live_preview_quality: int
    live_preview_idle_timeout_seconds: int
    ai_vision_enabled: bool
    ai_vision_backend: str
    ai_vision_model_path: str
    ai_vision_input_size: int
    ai_vision_confidence_threshold: float
    ai_vision_nms_threshold: float
    ai_vision_min_interval_seconds: float
    ai_vision_trigger_mode: str
    ai_vision_person_confirm_threshold: float
    ai_vision_dnn_engine: str
    ai_vision_runtime: str
    ai_vision_pool_size: int


class UpdateConfigRequest(BaseModel):
    host: Optional[str] = None
    port: Optional[int] = None
    debug: Optional[bool] = None
    cors_origins: Optional[str] = None
    auth_enabled: Optional[bool] = None
    operator_token: Optional[str] = None
    enable_voice: Optional[bool] = None
    enable_push: Optional[bool] = None
    wechat_enabled: Optional[bool] = None
    wechat_app_id: Optional[str] = None
    wechat_app_secret: Optional[str] = None
    wechat_template_id_trap: Optional[str] = None
    wechat_template_id_door_block: Optional[str] = None
    alarm_cooldown: Optional[int] = None
    work_order_auto_reminder_enabled: Optional[bool] = None
    work_order_auto_reminder_interval_seconds: Optional[int] = None
    work_order_auto_reminder_quiet_hours_start: Optional[str] = None
    work_order_auto_reminder_quiet_hours_end: Optional[str] = None
    tts_enabled: Optional[bool] = None
    tts_engine: Optional[str] = None
    voice_volume: Optional[float] = None
    tts_provider: Optional[str] = None
    custom_tts_provider: Optional[str] = None
    custom_tts_endpoint: Optional[str] = None
    custom_tts_api_key: Optional[str] = None
    custom_tts_voice_id: Optional[str] = None
    custom_tts_format: Optional[str] = None
    custom_tts_speed: Optional[float] = None
    voice_preset_messages: Optional[dict[str, str]] = None
    log_level: Optional[str] = None
    default_suspect_threshold: Optional[int] = None
    default_tip_time: Optional[int] = None
    default_door_block_time: Optional[int] = None
    default_door_stable_time: Optional[int] = None
    default_door_variance: Optional[float] = None
    default_flow_threshold: Optional[float] = None
    live_preview_enabled: Optional[bool] = None
    live_preview_target_fps: Optional[int] = None
    live_preview_max_width: Optional[int] = None
    live_preview_quality: Optional[int] = None
    live_preview_idle_timeout_seconds: Optional[int] = None
    ai_vision_enabled: Optional[bool] = None
    ai_vision_backend: Optional[str] = None
    ai_vision_model_path: Optional[str] = None
    ai_vision_input_size: Optional[int] = None
    ai_vision_confidence_threshold: Optional[float] = None
    ai_vision_nms_threshold: Optional[float] = None
    ai_vision_min_interval_seconds: Optional[float] = None
    ai_vision_trigger_mode: Optional[str] = None
    ai_vision_person_confirm_threshold: Optional[float] = None
    ai_vision_dnn_engine: Optional[str] = None
    ai_vision_runtime: Optional[str] = None
    ai_vision_pool_size: Optional[int] = None


class VoiceTestRequest(BaseModel):
    text: Optional[str] = None
    elevator_id: Optional[str] = None


def _normalize_voice_preset_messages(value) -> dict[str, str]:
    messages = VoiceService.PRESET_MESSAGES.copy()
    if isinstance(value, dict):
        for key, text in value.items():
            normalized_key = str(key or "").strip()
            normalized_text = str(text or "").strip()
            if normalized_key in messages and normalized_text:
                messages[normalized_key] = normalized_text
    return messages


def _serialize_config(config) -> dict:
    return {
        "host": config.host,
        "port": config.port,
        "debug": config.debug,
        "cors_origins": str(getattr(config, "cors_origins", "") or ""),
        "auth_enabled": getattr(config, "auth_enabled", False),
        "enable_voice": config.enable_voice,
        "enable_push": config.enable_push,
        "wechat_enabled": getattr(config, "wechat_enabled", False),
        "wechat_app_id": getattr(config, "wechat_app_id", ""),
        "wechat_app_secret": getattr(config, "wechat_app_secret", ""),
        "wechat_template_id_trap": getattr(config, "wechat_template_id_trap", ""),
        "wechat_template_id_door_block": getattr(config, "wechat_template_id_door_block", ""),
        "alarm_cooldown": config.alarm_cooldown,
        "work_order_auto_reminder_enabled": bool(getattr(config, "work_order_auto_reminder_enabled", True)),
        "work_order_auto_reminder_interval_seconds": int(getattr(config, "work_order_auto_reminder_interval_seconds", 60) or 60),
        "work_order_auto_reminder_quiet_hours_start": str(getattr(config, "work_order_auto_reminder_quiet_hours_start", "") or ""),
        "work_order_auto_reminder_quiet_hours_end": str(getattr(config, "work_order_auto_reminder_quiet_hours_end", "") or ""),
        "tts_enabled": config.tts_enabled,
        "tts_engine": config.tts_engine,
        "voice_volume": config.voice_volume,
        "tts_provider": str(getattr(config, "tts_provider", "local") or "local"),
        "custom_tts_provider": str(getattr(config, "custom_tts_provider", "custom_http") or "custom_http"),
        "custom_tts_endpoint": str(getattr(config, "custom_tts_endpoint", "") or ""),
        "custom_tts_api_key": "",
        "custom_tts_api_key_configured": bool(getattr(config, "custom_tts_api_key", "")),
        "custom_tts_voice_id": str(getattr(config, "custom_tts_voice_id", "") or ""),
        "custom_tts_format": str(getattr(config, "custom_tts_format", "wav") or "wav"),
        "custom_tts_speed": float(getattr(config, "custom_tts_speed", 1.0) or 1.0),
        "voice_preset_messages": _normalize_voice_preset_messages(
            getattr(config, "voice_preset_messages", {})
        ),
        "log_level": config.log_level,
        "default_suspect_threshold": config.default_suspect_threshold,
        "default_tip_time": config.default_tip_time,
        "default_door_block_time": config.default_door_block_time,
        "default_door_stable_time": config.default_door_stable_time,
        "default_door_variance": config.default_door_variance,
        "default_flow_threshold": config.default_flow_threshold,
        "live_preview_enabled": bool(getattr(config, "live_preview_enabled", True)),
        "live_preview_target_fps": normalize_live_preview_target_fps(
            getattr(config, "live_preview_target_fps", 45)
        ),
        "live_preview_max_width": normalize_live_preview_max_width(
            getattr(config, "live_preview_max_width", 1280)
        ),
        "live_preview_quality": normalize_live_preview_quality(
            getattr(config, "live_preview_quality", 70)
        ),
        "live_preview_idle_timeout_seconds": normalize_live_preview_idle_timeout(
            getattr(config, "live_preview_idle_timeout_seconds", 15)
        ),
        "ai_vision_enabled": bool(getattr(config, "ai_vision_enabled", False)),
        "ai_vision_backend": str(getattr(config, "ai_vision_backend", "opencv_dnn_onnx") or "opencv_dnn_onnx"),
        "ai_vision_model_path": str(getattr(config, "ai_vision_model_path", "") or ""),
        "ai_vision_input_size": int(getattr(config, "ai_vision_input_size", 640) or 640),
        "ai_vision_confidence_threshold": float(getattr(config, "ai_vision_confidence_threshold", 0.35) or 0.35),
        "ai_vision_nms_threshold": float(getattr(config, "ai_vision_nms_threshold", 0.45) or 0.45),
        "ai_vision_min_interval_seconds": float(getattr(config, "ai_vision_min_interval_seconds", 1.0) or 1.0),
        "ai_vision_trigger_mode": str(getattr(config, "ai_vision_trigger_mode", "candidate") or "candidate"),
        "ai_vision_person_confirm_threshold": float(
            getattr(config, "ai_vision_person_confirm_threshold", 0.55) or 0.55
        ),
        "ai_vision_dnn_engine": str(getattr(config, "ai_vision_dnn_engine", "auto") or "auto"),
        "ai_vision_runtime": str(getattr(config, "ai_vision_runtime", "auto") or "auto"),
        "ai_vision_pool_size": int(getattr(config, "ai_vision_pool_size", 0) or 0),
    }


def _create_voice_service_from_config(config) -> VoiceService:
    tts_enabled = bool(getattr(config, "tts_enabled", False))
    service = VoiceService(
        enabled=bool(getattr(config, "enable_voice", False)),
        engine=getattr(config, "tts_engine", "pyttsx3") if tts_enabled else "pyttsx3",
        tts_provider=getattr(config, "tts_provider", "local") if tts_enabled else "local",
        custom_tts_provider=getattr(config, "custom_tts_provider", "custom_http"),
        custom_tts_endpoint=getattr(config, "custom_tts_endpoint", ""),
        custom_tts_api_key=getattr(config, "custom_tts_api_key", ""),
        custom_tts_voice_id=getattr(config, "custom_tts_voice_id", ""),
        custom_tts_format=getattr(config, "custom_tts_format", "wav"),
        custom_tts_speed=float(getattr(config, "custom_tts_speed", 1.0) or 1.0),
        preset_messages=_normalize_voice_preset_messages(getattr(config, "voice_preset_messages", {})),
    )
    service.set_volume(float(getattr(config, "voice_volume", 0.8)))
    return service


_VOICE_CAMERA_BLOCKED_STATUSES = {
    "adapter_missing",
    "cloud_only_blocked",
    "device_audio_disabled",
    "nvr_required",
    "vendor_unknown",
}


def _classify_voice_test_result(result: dict) -> str:
    delivery_target = str(result.get("delivery_target", "") or "")
    camera_status = str(result.get("camera_delivery_status", "") or "")
    camera_route = str(result.get("camera_route_strategy", "") or "")
    blocked_reason = str(result.get("camera_blocked_reason", "") or "")
    message = str(result.get("message", "") or "")

    if delivery_target == "camera_speaker" and camera_status == "delivered":
        return "camera_delivered"
    if blocked_reason == "not_selected" or camera_route == "not_selected":
        return "camera_blocked"
    if camera_status in _VOICE_CAMERA_BLOCKED_STATUSES or message == "camera_delivery_blocked":
        return "camera_blocked"
    if delivery_target == "local_speaker":
        return "camera_failed_local_fallback" if result.get("fallback_used") else "local_speaker_only"
    if camera_status == "delivery_failed" or message == "camera_delivery_failed":
        return "camera_failed"
    return "not_executed"


def _get_voice_camera_blocked_reason(result: dict, field_result: str) -> str:
    camera_status = str(result.get("camera_delivery_status", "") or "")
    camera_route = str(result.get("camera_route_strategy", "") or "")
    blocked_reason = str(result.get("camera_blocked_reason", "") or "")
    message = str(result.get("message", "") or "")

    if blocked_reason:
        return blocked_reason
    if camera_route == "not_selected":
        return "not_selected"
    if field_result == "camera_blocked":
        return camera_status or message
    if field_result in {"camera_failed", "camera_failed_local_fallback"}:
        return camera_status or "delivery_failed"
    if field_result == "local_speaker_only" and camera_status == "not_evaluated":
        return "not_selected"
    return ""


def _append_voice_test_audit_event(config, request: Request, result: dict, elevator=None):
    test_id = str(result.get("test_id") or "")
    elevator_id = str(getattr(elevator, "id", "") or "")
    elevator_name = str(getattr(elevator, "name", "") or "")

    append_audit_event(
        config,
        request=request,
        action="voice.test",
        resource_type="voice_test",
        resource_id=test_id,
        resource_name=elevator_name or "未选择电梯",
        details={
            "test_id": test_id,
            "tested_at": result.get("tested_at", ""),
            "field_result": result.get("field_result", ""),
            "delivery_target": result.get("delivery_target", ""),
            "accepted": bool(result.get("accepted")),
            "message": result.get("message", ""),
            "elevator_id": elevator_id,
            "elevator_name": elevator_name,
            "camera_vendor": result.get("camera_vendor", ""),
            "camera_model": result.get("camera_model", ""),
            "camera_delivery_supported": bool(result.get("camera_delivery_supported")),
            "camera_delivery_status": result.get("camera_delivery_status", ""),
            "camera_delivery_backend": result.get("camera_delivery_backend", ""),
            "camera_delivery_message": result.get("camera_delivery_message", ""),
            "camera_blocked_reason": result.get("camera_blocked_reason", ""),
            "fallback_used": bool(result.get("fallback_used")),
            "fallback_message": result.get("fallback_message", ""),
            "runtime_available": bool(result.get("runtime_available")),
            "engine": result.get("engine", ""),
        },
    )


def _build_ai_vision_resource_plan(config) -> dict:
    enabled = bool(getattr(config, "ai_vision_enabled", False))
    if not enabled:
        return {
            "mode": "关闭",
            "cpu_only_max_channels": 0,
            "recommended_input_size": int(getattr(config, "ai_vision_input_size", 320) or 320),
            "recommended_interval_seconds": float(getattr(config, "ai_vision_min_interval_seconds", 1.0) or 1.0),
            "estimated_cpu_increase_percent": {
                "per_channel": [0, 0],
                "three_channels": [0, 0],
                "sixteen_channels": [0, 0],
            },
        }

    mode = "固定间隔人员检测"
    input_size = int(getattr(config, "ai_vision_input_size", 640) or 640)
    interval_seconds = float(getattr(config, "ai_vision_min_interval_seconds", 1.0) or 1.0)
    return {
        "mode": mode,
        "capacity_status": "requires_field_measurement",
        "guidance": "先测 1 路，观察 CPU、内存、推理延时和结果过期；通过后逐路增加",
        "recommended_input_size": input_size,
        "recommended_interval_seconds": interval_seconds,
        "estimated_cpu_increase_percent": {},
    }


def _build_ai_vision_preflight(config) -> dict:
    from ..core.ai_vision_detector import AIVisionConfig, resolve_ai_runtime_and_pool
    from ..core.onnx_runtime_backend import detect_accelerator_capabilities

    enabled = bool(getattr(config, "ai_vision_enabled", False))
    backend = str(getattr(config, "ai_vision_backend", "opencv_dnn_onnx") or "opencv_dnn_onnx")
    model_path = str(getattr(config, "ai_vision_model_path", "") or "").strip()
    input_size = int(getattr(config, "ai_vision_input_size", 640) or 640)
    configured_runtime = str(getattr(config, "ai_vision_runtime", "auto") or "auto").strip().lower()
    configured_pool_size = int(getattr(config, "ai_vision_pool_size", 0) or 0)
    accelerators = detect_accelerator_capabilities()
    effective_runtime, effective_pool_size = resolve_ai_runtime_and_pool(
        AIVisionConfig(
            enabled=enabled,
            backend=backend,
            model_path=model_path,
            input_size=input_size,
            runtime=configured_runtime,
            pool_size=configured_pool_size,
        )
    )
    resource_plan = _build_ai_vision_resource_plan(config)
    warnings: list[str] = ["纯视频方案需要有效人体模型；模型不可用时暂停疑似困人预警，门状态监测继续运行"]
    if model_path and Path(model_path).name.lower() == "yolov8n.onnx" and input_size != 640:
        warnings.append("内置 yolov8n.onnx 需使用 640 输入尺寸，当前尺寸可能导致推理异常或回退 CPU")
    if (
        configured_runtime in {"directml", "cuda", "openvino", "cpu"}
        and not accelerators.get("onnxruntime_installed")
    ):
        warnings.append("当前环境未安装 ONNX Runtime 加速包，运行时将自动回退 OpenCV CPU")
    supported_model_suffixes = {
        "opencv_dnn_onnx": {".onnx"},
        "ultralytics_yolo": {".pt", ".onnx"},
    }

    if not enabled:
        return {
            "enabled": False,
            "ready": False,
            "status": "disabled",
            "message": "人员识别未启用，疑似困人预警不可用",
            "backend": backend,
            "model_path": model_path,
            "input_size": input_size,
            "trigger_mode": "always",
            "person_evidence_policy": "model_required",
            "runtime_inference_verified": False,
            "min_interval_seconds": float(getattr(config, "ai_vision_min_interval_seconds", 1.0) or 1.0),
            "dnn_engine": str(getattr(config, "ai_vision_dnn_engine", "auto") or "auto"),
            "runtime": configured_runtime,
            "effective_runtime": effective_runtime,
            "pool_size": configured_pool_size,
            "effective_pool_size": effective_pool_size,
            "accelerators": accelerators,
            "resource_plan": resource_plan,
            "warnings": warnings,
        }

    if backend not in supported_model_suffixes:
        warnings.append("当前推理后端暂不支持")
        status = "unsupported_backend"
        message = "推理后端暂不支持"
        ready = False
    elif not model_path:
        warnings.append("请先填写可访问的本地模型文件路径")
        status = "unconfigured"
        message = "模型路径未配置"
        ready = False
    elif not Path(model_path).is_file():
        warnings.append("请先填写可访问的本地模型文件路径")
        status = "model_missing"
        message = "模型文件不存在"
        ready = False
    elif Path(model_path).suffix.lower() not in supported_model_suffixes[backend]:
        warnings.append("当前仅支持本地模型文件格式")
        status = "unsupported_model_format"
        message = "模型格式暂不支持"
        ready = False
    else:
        status = "ready"
        message = "模型文件配置通过，需运行监控验证推理"
        ready = True

    return {
        "enabled": enabled,
        "ready": ready,
        "status": status,
        "message": message,
        "backend": backend,
        "model_path": model_path,
        "input_size": input_size,
        "trigger_mode": "always",
        "person_evidence_policy": "model_required",
        "runtime_inference_verified": False,
        "min_interval_seconds": float(getattr(config, "ai_vision_min_interval_seconds", 1.0) or 1.0),
        "dnn_engine": str(getattr(config, "ai_vision_dnn_engine", "auto") or "auto"),
        "runtime": configured_runtime,
        "effective_runtime": effective_runtime,
        "pool_size": configured_pool_size,
        "effective_pool_size": effective_pool_size,
        "accelerators": accelerators,
        "resource_plan": resource_plan,
        "warnings": warnings,
    }


def _build_rust_engine_channel_contracts(elevator_service) -> list[dict]:
    if not elevator_service:
        return []

    get_all_elevators = getattr(elevator_service, "get_all_elevators", None)
    if not callable(get_all_elevators):
        return []

    contracts: list[dict] = []
    for elevator in get_all_elevators() or []:
        rtsp_url = str(getattr(elevator, "rtsp_url", "") or "").strip()
        elevator_id = str(getattr(elevator, "id", "") or "").strip()
        if not elevator_id or not rtsp_url:
            continue

        contracts.append(
            {
                "elevator_id": elevator_id,
                "elevator_name": str(getattr(elevator, "name", "") or elevator_id).strip(),
                "rtsp_url": rtsp_url,
                "process_interval_ms": 100,
                "frame_skip": 0,
            }
        )

    return contracts


def _resolve_config_path(config=None, request: Request | None = None) -> Path:
    env_path = os.environ.get("ELEVATOR_MONITOR_CONFIG_PATH")
    if env_path:
        return Path(env_path).resolve()

    runtime = get_runtime_optional(request) if request is not None else None
    if runtime and runtime.config_path is not None:
        return Path(runtime.config_path).resolve()

    config_path = getattr(config, "_config_path", None) if config is not None else None
    if config_path:
        return Path(config_path).resolve()

    return Path(CONFIG_PATH).resolve()


def persist_runtime_config(config, request: Request | None = None) -> Path:
    global CONFIG_PATH

    config_path = _resolve_config_path(config=config, request=request)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config.save(str(config_path))
    CONFIG_PATH = config_path
    setattr(config, "_config_path", config_path)
    return config_path


def _reload_runtime_voice_service(config, request: Request | None = None, config_path: Path | None = None):
    runtime = get_runtime_optional(request) if request is not None else None
    if runtime is None:
        return None

    current_service = runtime.voice_service
    if getattr(runtime, 'voice_lab', None):
        runtime.voice_lab.close()
        runtime.voice_lab = None
    if current_service:
        current_service.stop()

    next_service = _create_voice_service_from_config(config)
    next_service.start()

    runtime.system_config = config
    runtime.voice_service = next_service
    next_service.prepare_alarm_audio()
    if config_path is not None:
        runtime.config_path = Path(config_path).resolve()

    return next_service


def _resolve_target_elevator(elevator_id: Optional[str], request: Request | None = None):
    if not elevator_id:
        return None

    runtime = get_runtime_optional(request) if request is not None else None
    elevator_service = runtime.elevator_service if runtime else None
    if elevator_service is None:
        from .elevators import get_elevator_service

        elevator_service = get_elevator_service()

    if not elevator_service:
        raise HTTPException(status_code=503, detail="elevator_service_unavailable")

    target_elevator = elevator_service.get_elevator(elevator_id)
    if not target_elevator:
        raise HTTPException(status_code=404, detail="elevator_not_found")
    return target_elevator


def _run_voice_preflight(config, target_elevator):
    voice_service = _create_voice_service_from_config(config)
    return voice_service.build_test_preflight(elevator=target_elevator)


def _run_voice_test(config, req: VoiceTestRequest, target_elevator):
    voice_service = _create_voice_service_from_config(config)
    return voice_service.play_test_message(
        req.text,
        synchronous=True,
        elevator=target_elevator,
        require_elevator=True,
    )


@router.get("", response_model=SystemConfigResponse)
async def get_system_config(request: Request):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")
    return _serialize_config(config)


@router.put("", response_model=SystemConfigResponse)
async def update_system_config(
    req: UpdateConfigRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    from ..services.project_access_guard import access_store
    access = access_store(request)
    if access and access.isolation_enabled() and (
        req.auth_enabled is False or
        (req.operator_token is not None and not req.operator_token.strip())
    ):
        raise HTTPException(409, '已启用项目隔离，请保留管理员登录和有效令牌；可设置新令牌进行轮换。')
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    changed_fields = list(req.model_dump(exclude_none=True).keys())

    if req.host is not None:
        config.host = req.host
    if req.port is not None:
        config.port = req.port
    if req.debug is not None:
        config.debug = req.debug
    if req.cors_origins is not None:
        config.cors_origins = req.cors_origins
    if req.auth_enabled is not None:
        config.auth_enabled = req.auth_enabled
    if req.operator_token is not None:
        config.operator_token = req.operator_token
    if req.enable_voice is not None:
        config.enable_voice = req.enable_voice
    if req.enable_push is not None:
        config.enable_push = req.enable_push
    if req.wechat_enabled is not None:
        config.wechat_enabled = req.wechat_enabled
    if req.wechat_app_id is not None:
        config.wechat_app_id = req.wechat_app_id
    if req.wechat_app_secret is not None:
        config.wechat_app_secret = req.wechat_app_secret
    if req.wechat_template_id_trap is not None:
        config.wechat_template_id_trap = req.wechat_template_id_trap
    if req.wechat_template_id_door_block is not None:
        config.wechat_template_id_door_block = req.wechat_template_id_door_block
    if req.alarm_cooldown is not None:
        config.alarm_cooldown = req.alarm_cooldown
    if req.work_order_auto_reminder_enabled is not None:
        config.work_order_auto_reminder_enabled = req.work_order_auto_reminder_enabled
    if req.work_order_auto_reminder_interval_seconds is not None:
        config.work_order_auto_reminder_interval_seconds = req.work_order_auto_reminder_interval_seconds
    if req.work_order_auto_reminder_quiet_hours_start is not None:
        config.work_order_auto_reminder_quiet_hours_start = req.work_order_auto_reminder_quiet_hours_start.strip()
    if req.work_order_auto_reminder_quiet_hours_end is not None:
        config.work_order_auto_reminder_quiet_hours_end = req.work_order_auto_reminder_quiet_hours_end.strip()
    if req.tts_enabled is not None:
        config.tts_enabled = req.tts_enabled
    if req.tts_engine is not None:
        config.tts_engine = req.tts_engine
    if req.voice_volume is not None:
        config.voice_volume = req.voice_volume
    if req.tts_provider is not None:
        provider = req.tts_provider.strip().lower()
        config.tts_provider = provider if provider in {"local", "custom_http"} else "local"
    if req.custom_tts_provider is not None:
        provider = req.custom_tts_provider.strip().lower()
        config.custom_tts_provider = provider or "custom_http"
    if req.custom_tts_endpoint is not None:
        config.custom_tts_endpoint = req.custom_tts_endpoint.strip()
    if req.custom_tts_api_key is not None and req.custom_tts_api_key.strip():
        config.custom_tts_api_key = req.custom_tts_api_key.strip()
    if req.custom_tts_voice_id is not None:
        config.custom_tts_voice_id = req.custom_tts_voice_id.strip()
    if req.custom_tts_format is not None:
        audio_format = req.custom_tts_format.strip().lower()
        config.custom_tts_format = audio_format if audio_format == "wav" else "wav"
    if req.custom_tts_speed is not None:
        config.custom_tts_speed = min(2.0, max(0.5, float(req.custom_tts_speed)))
    if req.voice_preset_messages is not None:
        config.voice_preset_messages = _normalize_voice_preset_messages(req.voice_preset_messages)
    if req.log_level is not None:
        config.log_level = req.log_level
    if req.default_suspect_threshold is not None:
        config.default_suspect_threshold = req.default_suspect_threshold
    if req.default_tip_time is not None:
        config.default_tip_time = req.default_tip_time
    if req.default_door_block_time is not None:
        config.default_door_block_time = req.default_door_block_time
    if req.default_door_stable_time is not None:
        config.default_door_stable_time = req.default_door_stable_time
    if req.default_door_variance is not None:
        config.default_door_variance = req.default_door_variance
    if req.default_flow_threshold is not None:
        config.default_flow_threshold = req.default_flow_threshold
    if req.live_preview_enabled is not None:
        config.live_preview_enabled = req.live_preview_enabled
    if req.live_preview_target_fps is not None:
        config.live_preview_target_fps = normalize_live_preview_target_fps(req.live_preview_target_fps)
    if req.live_preview_max_width is not None:
        config.live_preview_max_width = normalize_live_preview_max_width(req.live_preview_max_width)
    if req.live_preview_quality is not None:
        config.live_preview_quality = normalize_live_preview_quality(req.live_preview_quality)
    if req.live_preview_idle_timeout_seconds is not None:
        config.live_preview_idle_timeout_seconds = normalize_live_preview_idle_timeout(
            req.live_preview_idle_timeout_seconds
        )
    if req.ai_vision_enabled is not None:
        config.ai_vision_enabled = req.ai_vision_enabled
    if req.ai_vision_backend is not None:
        config.ai_vision_backend = req.ai_vision_backend.strip() or "opencv_dnn_onnx"
    if req.ai_vision_model_path is not None:
        config.ai_vision_model_path = req.ai_vision_model_path.strip()
    if req.ai_vision_input_size is not None:
        config.ai_vision_input_size = max(96, int(req.ai_vision_input_size))
    if req.ai_vision_confidence_threshold is not None:
        config.ai_vision_confidence_threshold = min(1.0, max(0.01, float(req.ai_vision_confidence_threshold)))
    if req.ai_vision_nms_threshold is not None:
        config.ai_vision_nms_threshold = min(1.0, max(0.01, float(req.ai_vision_nms_threshold)))
    if req.ai_vision_min_interval_seconds is not None:
        config.ai_vision_min_interval_seconds = max(0.1, float(req.ai_vision_min_interval_seconds))
    if req.ai_vision_trigger_mode is not None:
        config.ai_vision_trigger_mode = "always"
    if req.ai_vision_person_confirm_threshold is not None:
        config.ai_vision_person_confirm_threshold = min(
            1.0,
            max(0.01, float(req.ai_vision_person_confirm_threshold)),
        )
    if req.ai_vision_dnn_engine is not None:
        engine = req.ai_vision_dnn_engine.strip().lower()
        config.ai_vision_dnn_engine = engine if engine in {"auto", "classic", "new", "ort"} else "auto"
    if req.ai_vision_runtime is not None:
        rt = req.ai_vision_runtime.strip().lower()
        config.ai_vision_runtime = rt if rt in {"auto", "opencv", "directml", "cuda", "openvino", "cpu"} else "auto"
    if req.ai_vision_pool_size is not None:
        config.ai_vision_pool_size = max(0, min(16, int(req.ai_vision_pool_size)))

    config.updated_at = datetime.now()
    config_path = persist_runtime_config(config, request=request)
    set_config(config, config_path=config_path)
    _reload_runtime_voice_service(config, request=request, config_path=config_path)
    runtime = get_runtime_optional(request)
    if runtime and runtime.elevator_service:
        apply_system_config = getattr(runtime.elevator_service, "apply_system_config_to_monitors", None)
        if callable(apply_system_config):
            apply_system_config(config)
    if changed_fields:
        append_audit_event(
            config,
            request=request,
            action="config.update",
            resource_type="system_config",
            resource_id="system",
            resource_name="system.json",
            details=summarize_config_changes(changed_fields),
        )
    return _serialize_config(config)


@router.get("/ai-vision/preflight")
async def get_ai_vision_preflight(request: Request):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")
    return _build_ai_vision_preflight(config)


@router.get("/rust-engine/preflight")
async def get_rust_engine_preflight(request: Request):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    runtime = get_runtime_optional(request)
    elevator_service = runtime.elevator_service if runtime else None
    rust_engine = getattr(elevator_service, "rust_monitor_engine", None) if elevator_service else None
    if rust_engine is None:
        rust_engine = RustMonitorEngineAdapter.from_system_config(config)

    return rust_engine.self_check(
        force=True,
        channels=_build_rust_engine_channel_contracts(elevator_service),
    )


@router.post("/rust-engine/channels/{elevator_id}/probe")
async def probe_rust_engine_channel(
    elevator_id: str,
    request: Request,
    _: None = Depends(require_write_access),
):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    runtime = get_runtime_optional(request)
    elevator_service = runtime.elevator_service if runtime else None
    if elevator_service is None:
        from .elevators import get_elevator_service

        elevator_service = get_elevator_service()

    if not elevator_service:
        raise HTTPException(status_code=503, detail="电梯服务不可用")

    get_elevator = getattr(elevator_service, "get_elevator", None)
    elevator = get_elevator(elevator_id) if callable(get_elevator) else None
    if not elevator:
        raise HTTPException(status_code=404, detail="电梯不存在")

    return StreamProbeService().probe(elevator, timeout_seconds=2.0)


@router.get("/voice/preflight")
async def get_voice_preflight(request: Request, elevator_id: Optional[str] = None):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    target_elevator = _resolve_target_elevator(elevator_id, request=request)
    return await run_in_threadpool(_run_voice_preflight, config, target_elevator)


@router.post("/voice/test")
async def test_voice(req: VoiceTestRequest, request: Request, _: None = Depends(require_write_access)):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    target_elevator = _resolve_target_elevator(req.elevator_id, request=request)
    result = await run_in_threadpool(_run_voice_test, config, req, target_elevator)
    field_result = _classify_voice_test_result(result)
    result.update(
        {
            "test_id": uuid.uuid4().hex,
            "tested_at": datetime.now().isoformat(),
            "field_result": field_result,
            "camera_blocked_reason": _get_voice_camera_blocked_reason(result, field_result),
        }
    )
    if field_result == "camera_blocked":
        result["accepted"] = False
        result["delivery_target"] = "none"
    _append_voice_test_audit_event(config, request, result, elevator=target_elevator)
    return result
