"""MCP Server service (Direction A) implementing Streamable HTTP JSON-RPC 2.0."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from enum import Enum
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
from typing import Any, Callable
from urllib.parse import urlparse

from ..utils.secret_vault import SecretVault, is_encrypted_value, mask_secret


MCP_SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_MCP_PROTOCOL = "2025-03-26"
_AUTH_URL_CREDENTIALS_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)([^/@\s]+):([^/@\s]*)@")


def redact_stream_url(url: str | None) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if _AUTH_URL_CREDENTIALS_RE.match(text):
        return _AUTH_URL_CREDENTIALS_RE.sub(r"\1***@", text, count=1)
    if "@" in text and "://" in text:
        scheme, rest = text.split("://", 1)
        userinfo, host_part = rest.split("@", 1)
        if userinfo:
            return f"{scheme}://***@{host_part}"
    return text


def _is_masked_placeholder(value: str) -> bool:
    if not value:
        return True
    if set(value) <= {"*"}:
        return True
    return "***" in value


MCP_TOOL_CATALOG: list[dict[str, Any]] = [
    {
        "name": "get_system_overview",
        "title": "获取平台全局运行概览",
        "description": "获取电梯总数、监控运行路数、待处理/处置中告警数量、工单状态汇总及系统健康摘要。",
        "read_only": True,
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_elevators",
        "title": "查询电梯台账与实时状态",
        "description": "按项目、运行状态或关键词查询电梯台账、ROI 数量与坐标、检测阈值及当前实时检测状态（RTSP 凭据已脱敏）。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目名称精确过滤"},
                "status": {"type": "string", "description": "状态过滤（如 normal/alarm/offline/paused）"},
                "keyword": {"type": "string", "description": "按名称、位置或编号模糊匹配"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_elevator_detail",
        "title": "获取单台电梯详情与诊断信息",
        "description": "获取指定电梯的基础配置、ROI 坐标、检测阈值、监控运行态及诊断指标（凭据已脱敏）。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "elevator_id": {"type": "string", "description": "电梯唯一 ID"},
            },
            "required": ["elevator_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_elevator_snapshot",
        "title": "抓取电梯实时画面用于视觉看图画 ROI",
        "description": "返回指定电梯最新画面（作为 MCP image 内容块直接供外部大模型视觉查看）及 frame_size、现有 ROI 坐标；配合 update_elevator_rois_and_config 可由外部 Agent 自主识别并精调 ROI。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "elevator_id": {"type": "string", "description": "电梯唯一 ID"},
                "probe_rtsp_if_stopped": {"type": "boolean", "description": "监控未运行时是否临时探测拉取一帧 RTSP（默认 false）"},
                "draw_current_rois": {"type": "boolean", "description": "是否在返回图片上叠加绘制当前已有 ROI 框（默认 false）"},
                "max_width": {"type": "integer", "minimum": 320, "maximum": 1280, "description": "预览图最大宽度像素（默认 960）"},
            },
            "required": ["elevator_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_alarms",
        "title": "查询告警记录与统计",
        "description": "按状态、告警类型、电梯 ID 或日期范围查询告警列表及周期统计数据。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "pending / handling / resolved / closed"},
                "alarm_type": {"type": "string", "description": "trap / door_block / ebike / offline / other"},
                "elevator_id": {"type": "string", "description": "电梯 ID"},
                "days": {"type": "integer", "minimum": 1, "maximum": 365, "description": "统计天数（默认 30）"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "返回最大条数（默认 20）"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_work_orders",
        "title": "查询维保与救援工单",
        "description": "按状态、电梯 ID 或是否超时筛选平台工单及超时信息。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "pending / assigned / in_progress / completed / closed / open"},
                "elevator_id": {"type": "string", "description": "电梯 ID"},
                "overdue_only": {"type": "boolean", "description": "是否仅返回超时工单"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "返回最大条数（默认 20）"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_storage_and_ops_status",
        "title": "获取存储清理、备份与边端健康",
        "description": "查看磁盘占用、自动清理与热备份状态、License 及跨站点边端心跳概览。",
        "read_only": True,
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_audit_events",
        "title": "查询平台审计日志",
        "description": "检索平台关键配置变更、告警处置和 MCP 调用等操作审计轨迹。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "动作前缀（如 alarm. / mcp. / ai_llm.）"},
                "query": {"type": "string", "description": "关键词过滤"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "description": "返回条数（默认 30）"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "ai_analyze_alarm",
        "title": "调用大模型分析指定告警",
        "description": "调用平台已配置的 AI 大模型对指定告警（及可选本地抓拍图）进行风险研判与处置建议。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "alarm_id": {"type": "string", "description": "告警 ID"},
                "include_snapshot": {"type": "boolean", "description": "是否在配置了视觉模型时附带首张抓拍"},
            },
            "required": ["alarm_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "start_or_stop_monitor",
        "title": "启停电梯监控任务（写操作）",
        "description": "启动或停止指定电梯的实时视频监控（需在 MCP 设置中开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "elevator_id": {"type": "string", "description": "电梯 ID"},
                "action": {"type": "string", "enum": ["start", "stop"], "description": "start 或 stop"},
            },
            "required": ["elevator_id", "action"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "handle_alarm",
        "title": "处置或解除告警（写操作）",
        "description": "将告警标记为开始处置（start_handle）或已解决（resolve）（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "alarm_id": {"type": "string", "description": "告警 ID"},
                "action": {"type": "string", "enum": ["start_handle", "resolve"]},
                "handler": {"type": "string", "description": "处理人姓名"},
                "note": {"type": "string", "description": "处置备注"},
            },
            "required": ["alarm_id", "action"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "add_work_order_note",
        "title": "追加维保工单备注（写操作）",
        "description": "向未关闭的工单时间线追加处置记录备注（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_order_id": {"type": "string", "description": "工单 ID"},
                "note": {"type": "string", "description": "备注内容"},
                "operator_name": {"type": "string", "description": "署名（默认 MCP）"},
            },
            "required": ["work_order_id", "note"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "discover_lan_cameras",
        "title": "扫描局域网 ONVIF 摄像机",
        "description": "使用 ONVIF WS-Discovery 发现局域网内可接入的电梯摄像机及建议 RTSP 模板。",
        "read_only": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "timeout_seconds": {"type": "number", "description": "扫描超时时间（秒，默认 1.2）"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_assignees",
        "title": "查询责任人档案列表",
        "description": "获取所有维保/救援责任人的 ID、姓名、手机号与公众号 OpenID 绑定状态。",
        "read_only": True,
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "create_assignee",
        "title": "新建或复用责任人（写操作）",
        "description": "新增或按姓名复用责任人档案（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "责任人姓名"},
                "phone": {"type": "string", "description": "手机号"},
                "notes": {"type": "string", "description": "备注信息"},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "create_elevator",
        "title": "新建电梯接入（写操作）",
        "description": "向平台新增一台电梯配置（受 License 路数配额保护，需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "电梯名称"},
                "rtsp_url": {"type": "string", "description": "RTSP 视频流地址"},
                "building": {"type": "string", "description": "楼栋"},
                "floor": {"type": "string"},
                "location": {"type": "string", "description": "位置"},
                "camera_ip": {"type": "string"},
                "camera_vendor": {"type": "string"},
                "assignee_id": {"type": "string"},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "update_elevator_rois_and_config",
        "title": "更新电梯 ROI 坐标与检测阈值（写操作）",
        "description": "写入自定义 ROI 坐标或修改挡门/困人检测阈值、名称、RTSP、位置与责任人（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "elevator_id": {"type": "string", "description": "电梯 ID"},
                "name": {"type": "string", "description": "电梯名称"},
                "rtsp_url": {"type": "string", "description": "RTSP 流地址"},
                "building": {"type": "string"},
                "floor": {"type": "string"},
                "location": {"type": "string"},
                "camera_ip": {"type": "string"},
                "camera_vendor": {"type": "string"},
                "door_block_time": {"type": "integer", "minimum": 10, "maximum": 300},
                "suspect_threshold": {"type": "integer", "minimum": 15, "maximum": 300},
                "assignee_id": {"type": "string"},
                "rois": {
                    "type": "array",
                    "description": "ROI 对象数组",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": ["door", "detection", "doorway", "floor_display", "mask", "motion"],
                                "description": "ROI 类型",
                            },
                            "name": {"type": "string", "description": "ROI 名称"},
                            "x": {"type": "integer", "minimum": 0},
                            "y": {"type": "integer", "minimum": 0},
                            "width": {"type": "integer", "minimum": 20},
                            "height": {"type": "integer", "minimum": 20},
                            "frame_width": {"type": "integer", "minimum": 64},
                            "frame_height": {"type": "integer", "minimum": 64},
                        },
                        "required": ["type", "x", "y", "width", "height"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["elevator_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "auto_draw_elevator_rois",
        "title": "AI 自动识别并绘制电梯 ROI（写操作）",
        "description": "优先基于实时画面（视觉大模型 / OpenCV 门缝算法）或离线标准模板自动绘制门缝/检测/门槛等 ROI（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "elevator_id": {"type": "string", "description": "电梯 ID"},
                "apply": {"type": "boolean", "description": "是否直接保存到电梯配置（默认 true）"},
                "use_llm_vision": {"type": "boolean", "description": "是否优先使用视觉大模型（默认 true）"},
                "probe_rtsp_if_stopped": {"type": "boolean", "description": "监控未运行时是否探测拉取一帧 RTSP（默认 false）"},
            },
            "required": ["elevator_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "confirm_door_baseline",
        "title": "确认电梯门状态基线（写操作）",
        "description": "确认指定电梯的门状态基线并解除交付门禁阻塞项（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "elevator_id": {"type": "string", "description": "电梯 ID"},
                "note": {"type": "string", "description": "确认备注"},
            },
            "required": ["elevator_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "update_system_settings",
        "title": "安全更新系统与存储保留参数（写操作）",
        "description": "安全更新告警冷却、语音/推送开关、AI 视觉复核参数及证据保留/备份策略（不可修改鉴权令牌，需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "alarm_cooldown": {"type": "integer", "minimum": 5, "maximum": 3600},
                "enable_voice": {"type": "boolean"},
                "enable_push": {"type": "boolean"},
                "ai_vision_enabled": {"type": "boolean"},
                "ai_vision_confidence_threshold": {"type": "number", "minimum": 0.1, "maximum": 0.99},
                "work_order_auto_reminder_enabled": {"type": "boolean"},
                "work_order_auto_reminder_interval_seconds": {"type": "integer", "minimum": 60, "maximum": 86400},
                "auto_cleanup_enabled": {"type": "boolean"},
                "evidence_retention_days": {"type": "integer", "minimum": 1, "maximum": 3650},
                "log_retention_days": {"type": "integer", "minimum": 1, "maximum": 3650},
                "backup_retention_count": {"type": "integer", "minimum": 1, "maximum": 100},
                "scheduled_backup_enabled": {"type": "boolean"},
                "backup_interval_hours": {"type": "integer", "minimum": 1, "maximum": 720},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
    {
        "name": "auto_provision_elevator",
        "title": "全自动一站式接入新梯（写操作）",
        "description": "自动绑定或创建责任人、新增或更新电梯、应用阈值、启动监控并自动绘制 ROI（需开启允许写操作）。",
        "read_only": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "电梯名称"},
                "rtsp_url": {"type": "string", "description": "RTSP 流地址"},
                "building": {"type": "string"},
                "floor": {"type": "string"},
                "location": {"type": "string"},
                "camera_ip": {"type": "string"},
                "camera_vendor": {"type": "string"},
                "assignee_name": {"type": "string"},
                "assignee_phone": {"type": "string"},
                "assignee_id": {"type": "string"},
                "auto_roi": {"type": "boolean"},
                "start_monitor": {"type": "boolean"},
                "door_block_time": {"type": "integer", "minimum": 10, "maximum": 300},
                "suspect_threshold": {"type": "integer", "minimum": 15, "maximum": 300},
                "update_if_exists": {"type": "boolean"},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    },
]

MCP_TOOL_BY_NAME: dict[str, dict[str, Any]] = {item["name"]: item for item in MCP_TOOL_CATALOG}

MCP_RESOURCE_CATALOG: list[dict[str, Any]] = [
    {
        "uri": "elevator://system/overview",
        "name": "系统全局运行概览",
        "description": "当前在线电梯、告警和工单的 JSON 摘要快照。",
        "mimeType": "application/json",
    },
    {
        "uri": "elevator://elevators/list",
        "name": "电梯台账实时列表",
        "description": "全部电梯及其监控状态的只读列表（敏感信息已脱敏）。",
        "mimeType": "application/json",
    },
    {
        "uri": "elevator://alarms/recent",
        "name": "近期告警清单",
        "description": "最近 30 条告警记录与统计汇总。",
        "mimeType": "application/json",
    },
    {
        "uri": "elevator://storage/status",
        "name": "存储清理与备份状态",
        "description": "磁盘水位、保留策略和热备份诊断信息。",
        "mimeType": "application/json",
    },
]


@dataclass
class McpServerConfig:
    enabled: bool = False
    auth_mode: str = "mcp_token"  # "mcp_token" | "operator_token"
    mcp_token: str = ""
    allow_write_tools: bool = False
    enabled_tools: list[str] = field(default_factory=list)
    max_requests_per_minute: int = 60
    public_endpoint_base_url: str = ""


class McpServerService:
    """Manages Direction-A MCP Server configuration, auth, rate limiting, and JSON-RPC dispatch."""

    def __init__(self, runtime_root: Path | str, *, vault: SecretVault | None = None):
        self.runtime_root = Path(runtime_root)
        self.config_path = self.runtime_root / "data" / "mcp_server_config.json"
        self.vault = vault or SecretVault(self.runtime_root)
        self._lock = threading.Lock()
        self._rate_buckets: dict[str, deque[float]] = {}
        self._recent_calls: deque[dict[str, Any]] = deque(maxlen=50)

    def _read_raw(self) -> dict[str, Any]:
        if not self.config_path.is_file():
            return {}
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_raw(self, payload: dict[str, Any]) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.config_path.parent,
            prefix=".mcp-srv-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            tmp_name = fh.name
        os.replace(tmp_name, self.config_path)

    def _get_config_unlocked(self, *, decrypt_secrets: bool = False) -> dict[str, Any]:
        raw = self._read_raw()
        cfg = asdict(McpServerConfig())
        for key in cfg:
            if key in raw and raw[key] is not None:
                cfg[key] = raw[key]

        if not isinstance(cfg["enabled_tools"], list):
            cfg["enabled_tools"] = []
        else:
            cfg["enabled_tools"] = [str(name) for name in cfg["enabled_tools"] if str(name) in MCP_TOOL_BY_NAME]

        stored_token = str(cfg.get("mcp_token") or "")
        cfg["mcp_token_configured"] = bool(stored_token)
        if decrypt_secrets:
            if stored_token:
                try:
                    cfg["mcp_token"] = self.vault.decrypt(stored_token)
                except ValueError:
                    cfg["mcp_token"] = ""
            else:
                cfg["mcp_token"] = ""
        else:
            cfg["mcp_token"] = mask_secret(stored_token) if stored_token else ""
        return cfg

    def get_config(self, *, decrypt_secrets: bool = False) -> dict[str, Any]:
        with self._lock:
            return self._get_config_unlocked(decrypt_secrets=decrypt_secrets)

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            existing = self._get_config_unlocked(decrypt_secrets=True)
            next_data = {k: existing[k] for k in McpServerConfig().__dict__.keys()}

            for key in next_data:
                if key not in updates or updates[key] is None:
                    continue
                val = updates[key]
                if key == "enabled":
                    next_data["enabled"] = bool(val)
                elif key == "allow_write_tools":
                    next_data["allow_write_tools"] = bool(val)
                elif key == "auth_mode":
                    mode = str(val).strip().lower()
                    if mode not in {"mcp_token", "operator_token"}:
                        raise ValueError("invalid_auth_mode")
                    next_data["auth_mode"] = mode
                elif key == "mcp_token":
                    candidate = str(val).strip()
                    if _is_masked_placeholder(candidate):
                        continue
                    next_data["mcp_token"] = self.vault.encrypt(candidate)
                elif key == "enabled_tools":
                    if not isinstance(val, list):
                        raise ValueError("invalid_enabled_tools")
                    next_data["enabled_tools"] = [
                        str(item).strip()
                        for item in val
                        if str(item).strip() in MCP_TOOL_BY_NAME
                    ]
                elif key == "max_requests_per_minute":
                    next_data["max_requests_per_minute"] = max(5, min(600, int(val)))
                elif key == "public_endpoint_base_url":
                    cleaned = str(val).strip().rstrip("/")
                    if cleaned:
                        parsed = urlparse(cleaned)
                        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                            raise ValueError("invalid_public_endpoint_base_url")
                    next_data["public_endpoint_base_url"] = cleaned

            # Auto-provision a token on first enable with mcp_token auth so the endpoint is ready.
            if (
                next_data.get("enabled")
                and next_data.get("auth_mode") == "mcp_token"
                and not str(next_data.get("mcp_token") or "")
            ):
                next_data["mcp_token"] = self.vault.encrypt(f"emcp_{secrets.token_urlsafe(24)}")

            stored = str(next_data.get("mcp_token") or "")
            if stored and not is_encrypted_value(stored):
                next_data["mcp_token"] = self.vault.encrypt(stored)

            self._write_raw(next_data)
            return self._get_config_unlocked(decrypt_secrets=False)

    def rotate_token(self) -> dict[str, Any]:
        plaintext = f"emcp_{secrets.token_urlsafe(24)}"
        with self._lock:
            existing = self._get_config_unlocked(decrypt_secrets=True)
            next_data = {k: existing[k] for k in McpServerConfig().__dict__.keys()}
            next_data["mcp_token"] = self.vault.encrypt(plaintext)
            self._write_raw(next_data)
            masked = self._get_config_unlocked(decrypt_secrets=False)
        return {
            "token": plaintext,
            "config": masked,
        }

    def check_rate_limit(self, client_key: str) -> bool:
        cfg = self.get_config(decrypt_secrets=False)
        limit = int(cfg.get("max_requests_per_minute", 60) or 60)
        now = time.monotonic()
        with self._lock:
            bucket = self._rate_buckets.setdefault(client_key or "unknown", deque())
            while bucket and (now - bucket[0]) > 60.0:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def record_call(
        self,
        *,
        method: str,
        tool_name: str = "",
        status: str = "ok",
        client_ip: str = "",
        duration_ms: int = 0,
        detail: str = "",
    ) -> None:
        with self._lock:
            self._recent_calls.appendleft(
                {
                    "timestamp": datetime.now().isoformat(),
                    "method": method,
                    "tool_name": tool_name,
                    "status": status,
                    "client_ip": client_ip,
                    "duration_ms": duration_ms,
                    "detail": detail[:180],
                }
            )

    def get_recent_calls(self, limit: int = 30) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 30), 50))
        with self._lock:
            return list(self._recent_calls)[:safe_limit]

    def get_tool_catalog(self) -> list[dict[str, Any]]:
        cfg = self.get_config(decrypt_secrets=False)
        allow_write = bool(cfg.get("allow_write_tools"))
        selected = set(cfg.get("enabled_tools") or [])
        items = []
        for tool in MCP_TOOL_CATALOG:
            permitted = tool["read_only"] or allow_write
            enabled = permitted and (not selected or tool["name"] in selected)
            items.append(
                {
                    "name": tool["name"],
                    "title": tool["title"],
                    "description": tool["description"],
                    "read_only": tool["read_only"],
                    "permitted": permitted,
                    "enabled": enabled,
                }
            )
        return items

    def get_visible_tools(self, *, can_write: bool = True) -> list[dict[str, Any]]:
        cfg = self.get_config(decrypt_secrets=False)
        allow_write = bool(cfg.get("allow_write_tools")) and bool(can_write)
        selected = set(cfg.get("enabled_tools") or [])
        visible = []
        for tool in MCP_TOOL_CATALOG:
            if not tool["read_only"] and not allow_write:
                continue
            if selected and tool["name"] not in selected:
                continue
            visible.append(
                {
                    "name": tool["name"],
                    "description": tool["description"],
                    "inputSchema": tool["inputSchema"],
                    "annotations": tool["annotations"],
                }
            )
        return visible

    @staticmethod
    def _json_default(value: Any) -> Any:
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        return str(value)

    @classmethod
    def _to_json_safe(cls, value: Any) -> Any:
        return json.loads(json.dumps(value, ensure_ascii=False, default=cls._json_default))

    @staticmethod
    def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": code,
                "message": message,
            },
        }

    def handle_jsonrpc(
        self,
        payload: Any,
        *,
        tool_executor: Callable[[str, dict[str, Any]], Any],
        resource_reader: Callable[[str], Any],
        client_ip: str = "unknown",
        can_write: bool = False,
    ) -> dict[str, Any] | None:
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
            req_id = payload.get("id") if isinstance(payload, dict) else None
            return self._jsonrpc_error(req_id, -32600, "Invalid JSON-RPC 2.0 Request")

        method = payload["method"]
        req_id = payload.get("id")
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

        if method in {"notifications/initialized", "notifications/cancelled"} or (
            method.startswith("notifications/") and req_id is None
        ):
            self.record_call(method=method, status="accepted", client_ip=client_ip)
            return None

        started = time.perf_counter()
        if method == "initialize":
            requested_version = str(params.get("protocolVersion") or "").strip()
            protocol_version = (
                requested_version if requested_version in MCP_SUPPORTED_PROTOCOLS else DEFAULT_MCP_PROTOCOL
            )
            result = {
                "protocolVersion": protocol_version,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": "elevator-monitoring-mcp",
                    "version": "1.0.0",
                },
                "instructions": (
                    "电梯智能监测平台 MCP 服务：可通过只读工具查询设备台账、ROI、告警、工单与存储态势，并可调用 "
                    "get_elevator_snapshot 获取实时画面图片用于视觉研判；当管理员开启写操作后，支持全自动接入新梯、"
                    "AI 自动画 ROI 或自定义精确绘制 ROI（update_elevator_rois_and_config）、确认门基线、处置告警/工单及调优安全参数。"
                ),
            }
            self.record_call(
                method="initialize",
                status="ok",
                client_ip=client_ip,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            tools = self.get_visible_tools(can_write=can_write)
            self.record_call(
                method="tools/list",
                status="ok",
                client_ip=client_ip,
                duration_ms=int((time.perf_counter() - started) * 1000),
                detail=f"{len(tools)} tools",
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

        if method == "tools/call":
            tool_name = str(params.get("name") or "").strip()
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not tool_name or not isinstance(arguments, dict):
                return self._jsonrpc_error(req_id, -32602, "Invalid tools/call parameters")

            visible_names = {item["name"] for item in self.get_visible_tools(can_write=can_write)}
            if tool_name not in MCP_TOOL_BY_NAME:
                self.record_call(method="tools/call", tool_name=tool_name, status="error", client_ip=client_ip, detail="unknown_tool")
                return self._jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name}")
            if tool_name not in visible_names:
                self.record_call(method="tools/call", tool_name=tool_name, status="forbidden", client_ip=client_ip, detail="tool_disabled")
                return self._jsonrpc_error(req_id, -32602, f"Tool is disabled or write access is not enabled: {tool_name}")

            try:
                tool_result = tool_executor(tool_name, arguments)
            except ValueError as exc:
                duration_ms = int((time.perf_counter() - started) * 1000)
                self.record_call(
                    method="tools/call",
                    tool_name=tool_name,
                    status="tool_error",
                    client_ip=client_ip,
                    duration_ms=duration_ms,
                    detail=str(exc),
                )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                        "isError": True,
                    },
                }
            except Exception as exc:
                duration_ms = int((time.perf_counter() - started) * 1000)
                self.record_call(
                    method="tools/call",
                    tool_name=tool_name,
                    status="error",
                    client_ip=client_ip,
                    duration_ms=duration_ms,
                    detail=str(exc),
                )
                return self._jsonrpc_error(req_id, -32603, f"Tool execution error: {exc}")

            duration_ms = int((time.perf_counter() - started) * 1000)
            self.record_call(
                method="tools/call",
                tool_name=tool_name,
                status="ok",
                client_ip=client_ip,
                duration_ms=duration_ms,
            )
            raw_dict = dict(tool_result) if isinstance(tool_result, dict) else {"result": tool_result}
            raw_images = raw_dict.pop("_mcp_images", None)
            structured = self._to_json_safe(raw_dict)
            content_blocks: list[dict[str, Any]] = [
                {"type": "text", "text": json.dumps(structured, ensure_ascii=False, indent=2)},
            ]
            if isinstance(raw_images, list):
                for item in raw_images:
                    if isinstance(item, dict) and item.get("data"):
                        content_blocks.append(
                            {
                                "type": "image",
                                "data": str(item["data"]),
                                "mimeType": str(item.get("mimeType") or "image/jpeg"),
                            }
                        )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": content_blocks,
                    "structuredContent": structured,
                    "isError": False,
                },
            }

        if method == "resources/list":
            self.record_call(method="resources/list", status="ok", client_ip=client_ip)
            return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": MCP_RESOURCE_CATALOG}}

        if method == "resources/read":
            uri = str(params.get("uri") or "").strip()
            known_uris = {item["uri"] for item in MCP_RESOURCE_CATALOG}
            if uri not in known_uris:
                return self._jsonrpc_error(req_id, -32602, f"Unknown resource URI: {uri}")
            try:
                data = self._to_json_safe(resource_reader(uri))
            except Exception as exc:
                return self._jsonrpc_error(req_id, -32603, f"Resource read failed: {exc}")
            self.record_call(method="resources/read", tool_name=uri, status="ok", client_ip=client_ip)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(data, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            }

        return self._jsonrpc_error(req_id, -32601, f"Method not found: {method}")
