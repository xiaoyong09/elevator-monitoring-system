"""OpenAI-compatible AI LLM / VLM service with encrypted API key storage."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import mimetypes
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from ..utils.secret_vault import SecretVault, is_encrypted_value, mask_secret


DEFAULT_SYSTEM_PROMPT = (
    "你是电梯安全监控与智能运维专家助手，请基于平台实时运行数据给出准确、简洁、可执行的中文分析与处置建议。"
)

LLM_PROVIDER_PRESETS: dict[str, dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "default_vision_model": "",
    },
    "dashscope": {
        "label": "阿里云百炼 / 通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "default_vision_model": "qwen-vl-plus",
    },
    "volcengine": {
        "label": "火山方舟 / 豆包",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "doubao-1-5-pro-32k-250115",
        "default_vision_model": "doubao-1-5-vision-pro-32k-250115",
    },
    "zhipu": {
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-flash",
        "default_vision_model": "glm-4v-flash",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "default_vision_model": "gpt-4o-mini",
    },
    "gemini": {
        "label": "Google Gemini (OpenAI 兼容)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "default_vision_model": "gemini-2.5-flash",
    },
    "ollama": {
        "label": "本地 Ollama / vLLM",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:7b",
        "default_vision_model": "qwen2.5vl:7b",
    },
    "openai_compatible": {
        "label": "自定义 OpenAI 兼容网关",
        "base_url": "",
        "default_model": "",
        "default_vision_model": "",
    },
}

MAX_SNAPSHOT_IMAGE_BYTES = 4 * 1024 * 1024
MAX_CONTEXT_JSON_CHARS = 12000


def _is_masked_placeholder(value: str) -> bool:
    if not value:
        return True
    if set(value) <= {"*"}:
        return True
    return "***" in value


def _validate_http_url(url: str) -> str:
    cleaned = str(url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("invalid_base_url")
    return cleaned.rstrip("/")


def _build_chat_completions_url(base_url: str) -> str:
    cleaned = str(base_url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("base_url_required")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _is_loopback_url(url: str) -> bool:
    host = (urlparse(str(url or "")).hostname or "").strip().lower()
    return host in {"127.0.0.1", "localhost", "::1"}


@dataclass
class AiLlmConfig:
    enabled: bool = False
    provider: str = "openai_compatible"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    vision_model: str = ""
    temperature: float = 0.2
    max_tokens: int = 1024
    timeout_seconds: float = 25.0
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    last_tested_at: str = ""
    last_test_ok: Optional[bool] = None
    last_test_message: str = ""
    last_test_latency_ms: Optional[int] = None


class AiLlmService:
    """Manages LLM API configuration and OpenAI-compatible chat/vision requests."""

    def __init__(
        self,
        runtime_root: Path | str,
        *,
        vault: SecretVault | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.runtime_root = Path(runtime_root)
        self.config_path = self.runtime_root / "data" / "ai_llm_config.json"
        self.vault = vault or SecretVault(self.runtime_root)
        self._transport = transport
        self._lock = threading.Lock()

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
            prefix=".ai-llm-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            tmp_name = fh.name
        os.replace(tmp_name, self.config_path)

    def _get_config_unlocked(self, *, decrypt_secrets: bool = False) -> dict[str, Any]:
        raw = self._read_raw()
        cfg = asdict(AiLlmConfig())
        for key in cfg:
            if key in raw and raw[key] is not None:
                cfg[key] = raw[key]

        stored_key = str(cfg.get("api_key") or "")
        cfg["api_key_configured"] = bool(stored_key)
        if decrypt_secrets:
            if stored_key:
                try:
                    cfg["api_key"] = self.vault.decrypt(stored_key)
                except ValueError:
                    cfg["api_key"] = ""
            else:
                cfg["api_key"] = ""
        else:
            cfg["api_key"] = mask_secret(stored_key) if stored_key else ""
        return cfg

    def get_config(self, *, decrypt_secrets: bool = False) -> dict[str, Any]:
        with self._lock:
            return self._get_config_unlocked(decrypt_secrets=decrypt_secrets)

    def get_presets(self) -> dict[str, dict[str, str]]:
        return {key: dict(val) for key, val in LLM_PROVIDER_PRESETS.items()}

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            existing = self._get_config_unlocked(decrypt_secrets=True)
            next_data = {k: existing[k] for k in AiLlmConfig().__dict__.keys()}

            if updates.get("clear_api_key"):
                next_data["api_key"] = ""

            for key in next_data:
                if key not in updates or updates[key] is None:
                    continue
                value = updates[key]
                if key == "api_key":
                    if updates.get("clear_api_key"):
                        continue
                    candidate = str(value).strip()
                    if _is_masked_placeholder(candidate):
                        continue
                    next_data["api_key"] = self.vault.encrypt(candidate)
                elif key == "provider":
                    provider = str(value).strip().lower() or "openai_compatible"
                    next_data["provider"] = provider if provider in LLM_PROVIDER_PRESETS else "openai_compatible"
                elif key == "base_url":
                    next_data["base_url"] = _validate_http_url(str(value))
                elif key in {"model", "vision_model", "system_prompt"}:
                    next_data[key] = str(value).strip()
                elif key == "temperature":
                    next_data["temperature"] = round(max(0.0, min(1.5, float(value))), 2)
                elif key == "max_tokens":
                    next_data["max_tokens"] = max(64, min(8192, int(value)))
                elif key == "timeout_seconds":
                    next_data["timeout_seconds"] = round(max(3.0, min(120.0, float(value))), 1)
                elif key == "enabled":
                    next_data["enabled"] = bool(value)

            # Re-encrypt plaintext keys if config file was written manually.
            current_key = str(next_data.get("api_key") or "")
            if current_key and not is_encrypted_value(current_key):
                next_data["api_key"] = self.vault.encrypt(current_key)

            self._write_raw(next_data)
            return self._get_config_unlocked(decrypt_secrets=False)

    def _resolve_effective_config(self, override: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self.get_config(decrypt_secrets=True)
        if not override:
            return cfg
        merged = dict(cfg)
        for key in (
            "enabled",
            "provider",
            "base_url",
            "model",
            "vision_model",
            "temperature",
            "max_tokens",
            "timeout_seconds",
            "system_prompt",
        ):
            if key in override and override[key] is not None:
                merged[key] = override[key]
        if override.get("clear_api_key"):
            merged["api_key"] = ""
        elif "api_key" in override and override["api_key"] is not None:
            candidate = str(override["api_key"]).strip()
            if not _is_masked_placeholder(candidate):
                merged["api_key"] = candidate
        if merged.get("base_url"):
            merged["base_url"] = _validate_http_url(str(merged["base_url"]))
        return merged

    def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        override: dict[str, Any] | None = None,
        use_vision_model: bool = False,
        max_tokens: int | None = None,
        require_enabled: bool = True,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            cfg = self._resolve_effective_config(override)
        except ValueError as exc:
            return {
                "ok": False,
                "content": "",
                "model": "",
                "usage": {},
                "latency_ms": 0,
                "error_code": str(exc),
                "message": "大模型 Base URL 格式不正确，需以 http:// 或 https:// 开头",
            }

        if require_enabled and not bool(cfg.get("enabled")):
            return {
                "ok": False,
                "content": "",
                "model": str(cfg.get("model") or ""),
                "usage": {},
                "latency_ms": 0,
                "error_code": "llm_disabled",
                "message": "大模型 API 尚未启用，请先在「AI 大模型与 MCP」中开启并保存配置",
            }

        base_url = str(cfg.get("base_url") or "").strip()
        if not base_url:
            return {
                "ok": False,
                "content": "",
                "model": "",
                "usage": {},
                "latency_ms": 0,
                "error_code": "base_url_required",
                "message": "请先填写大模型接口 Base URL",
            }

        model_name = str(
            (cfg.get("vision_model") or cfg.get("model")) if use_vision_model else cfg.get("model")
        ).strip()
        if not model_name:
            return {
                "ok": False,
                "content": "",
                "model": "",
                "usage": {},
                "latency_ms": 0,
                "error_code": "model_required",
                "message": "请先填写模型名称（Model）",
            }

        endpoint = _build_chat_completions_url(base_url)
        headers = {"Content-Type": "application/json"}
        api_key = str(cfg.get("api_key") or "").strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": float(cfg.get("temperature", 0.2)),
            "max_tokens": int(max_tokens or cfg.get("max_tokens", 1024)),
        }
        if tools:
            payload["tools"] = tools
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice
        timeout = float(cfg.get("timeout_seconds", 25.0) or 25.0)
        client_kwargs: dict[str, Any] = {
            "timeout": timeout,
            "trust_env": False if _is_loopback_url(endpoint) else True,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        started = time.perf_counter()
        try:
            with httpx.Client(**client_kwargs) as client:
                response = client.post(endpoint, headers=headers, json=payload)
        except httpx.TimeoutException:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "ok": False,
                "content": "",
                "model": model_name,
                "usage": {},
                "latency_ms": latency_ms,
                "error_code": "timeout",
                "message": f"请求大模型超时（>{timeout:g}s）",
            }
        except httpx.HTTPError as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "ok": False,
                "content": "",
                "model": model_name,
                "usage": {},
                "latency_ms": latency_ms,
                "error_code": "network_error",
                "message": f"网络请求失败: {exc}",
            }

        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            detail = response.text[:300]
            try:
                err_json = response.json()
                detail = str((err_json.get("error") or {}).get("message") or err_json.get("message") or detail)
            except Exception:
                pass
            return {
                "ok": False,
                "content": "",
                "model": model_name,
                "usage": {},
                "latency_ms": latency_ms,
                "error_code": f"http_{response.status_code}",
                "message": f"模型接口返回 HTTP {response.status_code}: {detail}",
            }

        try:
            body = response.json()
        except Exception:
            return {
                "ok": False,
                "content": "",
                "model": model_name,
                "usage": {},
                "latency_ms": latency_ms,
                "error_code": "invalid_json_response",
                "message": "模型接口返回了非 JSON 响应",
            }

        choices = body.get("choices") or []
        message_obj = (choices[0].get("message") or {}) if choices else {}
        raw_content = message_obj.get("content", "")
        if isinstance(raw_content, list):
            parts = [str(item.get("text") or "") for item in raw_content if isinstance(item, dict)]
            content = "\n".join(p for p in parts if p).strip()
        else:
            content = str(raw_content or "").strip()

        raw_tool_calls = message_obj.get("tool_calls") or []
        tool_calls: list[dict[str, Any]] = []
        if isinstance(raw_tool_calls, list):
            for idx, item in enumerate(raw_tool_calls):
                if not isinstance(item, dict):
                    continue
                fn = item.get("function") or {}
                name = str(fn.get("name") or item.get("name") or "").strip()
                if not name:
                    continue
                raw_args = fn.get("arguments", item.get("arguments", "{}"))
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        parsed_args = {}
                    raw_args_str = raw_args
                elif isinstance(raw_args, dict):
                    parsed_args = raw_args
                    raw_args_str = json.dumps(parsed_args, ensure_ascii=False)
                else:
                    parsed_args = {}
                    raw_args_str = "{}"
                tool_calls.append(
                    {
                        "id": str(item.get("id") or f"call_{idx + 1}"),
                        "type": "function",
                        "name": name,
                        "arguments": parsed_args,
                        "raw_arguments": raw_args_str,
                    }
                )

        if not content and not tool_calls:
            return {
                "ok": False,
                "content": "",
                "tool_calls": [],
                "model": str(body.get("model") or model_name),
                "usage": body.get("usage") or {},
                "latency_ms": latency_ms,
                "error_code": "empty_completion",
                "message": "模型返回内容为空",
            }

        return {
            "ok": True,
            "content": content,
            "tool_calls": tool_calls,
            "model": str(body.get("model") or model_name),
            "usage": body.get("usage") or {},
            "latency_ms": latency_ms,
            "error_code": "",
            "message": "ok",
        }

    def test_connection(
        self,
        override: dict[str, Any] | None = None,
        *,
        persist_result: bool = True,
    ) -> dict[str, Any]:
        result = self.chat_completion(
            [{"role": "user", "content": "请仅回复 OK"}],
            override=override,
            max_tokens=16,
            require_enabled=False,
        )
        now_iso = datetime.now().isoformat()
        summary = "连接成功" if result["ok"] else (result.get("message") or "连接失败")
        if persist_result and override is None:
            with self._lock:
                raw = self._read_raw()
                cfg = asdict(AiLlmConfig())
                cfg.update(raw)
                cfg["last_tested_at"] = now_iso
                cfg["last_test_ok"] = bool(result["ok"])
                cfg["last_test_message"] = summary[:240]
                cfg["last_test_latency_ms"] = result.get("latency_ms")
                self._write_raw(cfg)
        elif persist_result:
            # Record status alongside saved config only if URL/model match saved values.
            saved = self.get_config(decrypt_secrets=False)
            if (
                str(override.get("base_url") or "").rstrip("/") == str(saved.get("base_url") or "").rstrip("/")
                and str(override.get("model") or "") == str(saved.get("model") or "")
            ):
                with self._lock:
                    raw = self._read_raw()
                    cfg = asdict(AiLlmConfig())
                    cfg.update(raw)
                    cfg["last_tested_at"] = now_iso
                    cfg["last_test_ok"] = bool(result["ok"])
                    cfg["last_test_message"] = summary[:240]
                    cfg["last_test_latency_ms"] = result.get("latency_ms")
                    self._write_raw(cfg)

        return {
            **result,
            "tested_at": now_iso,
        }

    def ask_ops_assistant(
        self,
        question: str,
        *,
        context_snapshot: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        cleaned_question = str(question or "").strip()
        if not cleaned_question:
            return {
                "ok": False,
                "content": "",
                "model": "",
                "usage": {},
                "latency_ms": 0,
                "error_code": "question_required",
                "message": "请输入要咨询的问题",
            }

        cfg = self.get_config(decrypt_secrets=False)
        system_prompt = str(cfg.get("system_prompt") or DEFAULT_SYSTEM_PROMPT).strip()
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

        if context_snapshot:
            snapshot_text = json.dumps(context_snapshot, ensure_ascii=False, indent=2, default=str)
            if len(snapshot_text) > MAX_CONTEXT_JSON_CHARS:
                snapshot_text = snapshot_text[:MAX_CONTEXT_JSON_CHARS] + "\n... (context truncated)"
            messages.append(
                {
                    "role": "system",
                    "content": f"以下是当前电梯监控平台实时运行摘要数据（仅作事实依据，不要编造未出现的字段）：\n{snapshot_text}",
                }
            )

        for item in (history or [])[-8:]:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip().lower()
            content = str(item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content[:2000]})

        messages.append({"role": "user", "content": cleaned_question})
        return self.chat_completion(messages, require_enabled=True)

    def _load_safe_snapshot_data_url(self, image_path: Path | str | None) -> tuple[str | None, str]:
        if not image_path:
            return None, ""
        base_root = self.runtime_root.resolve()
        try:
            candidate = Path(image_path)
            if not candidate.is_absolute():
                candidate = base_root / candidate
            resolved = candidate.resolve()
        except OSError:
            return None, "invalid_image_path"

        if not resolved.is_relative_to(base_root):
            return None, "image_outside_runtime_root"
        if not resolved.is_file():
            return None, "image_not_found"
        try:
            size = resolved.stat().st_size
        except OSError:
            return None, "image_unreadable"
        if size <= 0 or size > MAX_SNAPSHOT_IMAGE_BYTES:
            return None, "image_size_out_of_range"

        mime_type, _ = mimetypes.guess_type(str(resolved))
        if not mime_type or not mime_type.startswith("image/"):
            mime_type = "image/jpeg"
        encoded = base64.b64encode(resolved.read_bytes()).decode("ascii")
        return f"data:{mime_type};base64,{encoded}", ""

    def analyze_alarm_snapshot(
        self,
        alarm_payload: dict[str, Any],
        *,
        image_path: Path | str | None = None,
    ) -> dict[str, Any]:
        cfg = self.get_config(decrypt_secrets=False)
        data_url, image_note = self._load_safe_snapshot_data_url(image_path)
        has_vision_model = bool(str(cfg.get("vision_model") or "").strip())
        use_vision = bool(data_url and has_vision_model)

        prompt_text = (
            "请对以下电梯告警事件进行研判，按「1. 风险评估」「2. 是否疑似误报及依据」「3. 建议立即执行的处置步骤」三部分简洁回复：\n"
            f"{json.dumps(alarm_payload, ensure_ascii=False, indent=2, default=str)}"
        )
        if use_vision and data_url:
            user_content: Any = [
                {"type": "text", "text": prompt_text},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]
        else:
            if image_path and not use_vision and not has_vision_model and not image_note:
                image_note = "no_vision_model_configured_fallback_text"
            user_content = prompt_text

        messages = [
            {"role": "system", "content": str(cfg.get("system_prompt") or DEFAULT_SYSTEM_PROMPT)},
            {"role": "user", "content": user_content},
        ]
        result = self.chat_completion(messages, use_vision_model=use_vision, require_enabled=True)
        result["used_snapshot"] = bool(use_vision)
        if image_note:
            result["snapshot_note"] = image_note
        return result
