"""
Hot-update and field profile backup/restore service.
"""

from __future__ import annotations

from dataclasses import fields as dataclass_fields
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import threading
from typing import Any
import zipfile

from ..models.assignee import Assignee
from ..models.elevator import Elevator


MAX_PATCH_BYTES = 50 * 1024 * 1024
FRONTEND_HISTORY_LIMIT = 10
FIELD_PROFILE_SCHEMA_VERSION = 1
REDACTED_CONFIG_KEYS = {
    "operator_token",
    "wechat_app_secret",
    "custom_tts_api_key",
    "push_webhook",
}
LOCAL_ONLY_CONFIG_KEYS = {
    "db_path",
    "log_path",
    "created_at",
    "updated_at",
}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sanitize_version_token(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(raw or "").strip()).strip(".-")
    return cleaned[:48]


def _swap_directory_windows_safe(next_dir: Path, active_dir: Path) -> None:
    """Replace active_dir with next_dir without leaving a broken state on Windows."""
    backup_dir = active_dir.parent / f"{active_dir.name}.old"
    if backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)

    moved_old = False
    if active_dir.exists():
        active_dir.rename(backup_dir)
        moved_old = True

    try:
        next_dir.rename(active_dir)
    except Exception:
        if moved_old and backup_dir.exists() and not active_dir.exists():
            backup_dir.rename(active_dir)
        raise
    else:
        if moved_old and backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)


def _list_assignees(db_service: Any) -> list[Any]:
    getter = getattr(db_service, "get_assignees", None) or getattr(db_service, "get_all_assignees", None)
    if getter is None:
        return []
    try:
        return list(getter(active_only=False))
    except TypeError:
        return list(getter())


class HotUpdateService:
    """Manage zero-restart frontend hot-updates and persistent field profile backups."""

    def __init__(self, runtime_root: Path, bundled_frontend_dist: Path, config_path: Path):
        self.runtime_root = Path(runtime_root).resolve()
        self.bundled_frontend_dist = Path(bundled_frontend_dist).resolve()
        self.config_path = Path(config_path).resolve()

        self.hot_root = self.runtime_root / "hot_updates"
        self.frontend_root = self.hot_root / "frontend"
        self.frontend_releases_dir = self.frontend_root / "releases"
        self.frontend_active_dir = self.frontend_root / "active"
        self.state_path = self.hot_root / "state.json"
        self.profile_backups_dir = self.runtime_root / "backups" / "field-profiles"

        self._lock = threading.RLock()

    def _read_state(self) -> dict[str, Any]:
        default_state: dict[str, Any] = {
            "active_frontend": None,
            "frontend_history": [],
            "last_backup_path": "",
        }
        if not self.state_path.is_file():
            return default_state
        try:
            loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_state
        if not isinstance(loaded, dict):
            return default_state
        return {
            "active_frontend": loaded.get("active_frontend"),
            "frontend_history": list(loaded.get("frontend_history") or []),
            "last_backup_path": str(loaded.get("last_backup_path") or ""),
        }

    def _write_state(self, state: dict[str, Any]) -> None:
        self.hot_root.mkdir(parents=True, exist_ok=True)
        temp_path = self.state_path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temp_path, self.state_path)

    def get_active_frontend_dist(self) -> Path:
        if (self.frontend_active_dir / "index.html").is_file():
            return self.frontend_active_dir
        return self.bundled_frontend_dist

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            state = self._read_state()
            hot_active = (self.frontend_active_dir / "index.html").is_file()
            active_frontend = state.get("active_frontend") if hot_active else None
            active_dist = self.frontend_active_dir if hot_active else self.bundled_frontend_dist
            return {
                "runtime_root": str(self.runtime_root),
                "data_dir": str(self.runtime_root / "data"),
                "config_path": str(self.config_path),
                "bundled_frontend_dist": str(self.bundled_frontend_dist),
                "active_frontend_dist": str(active_dist),
                "frontend_hot_update_active": hot_active,
                "active_frontend": active_frontend,
                "frontend_history": list(state.get("frontend_history") or []),
                "last_backup_path": state.get("last_backup_path") or "",
                "persistent_data_env": str(os.environ.get("ELEVATOR_MONITOR_DATA_DIR") or ""),
            }

    @staticmethod
    def _validate_member_parts(raw_name: str) -> list[str]:
        normalized = str(raw_name or "").replace("\\", "/").strip()
        if not normalized:
            raise ValueError("压缩包包含空路径")
        if normalized.startswith("/") or ":" in normalized:
            raise ValueError(f"压缩包包含非法路径: {raw_name}")
        parts = [part for part in normalized.split("/") if part and part != "."]
        if any(part == ".." for part in parts):
            raise ValueError(f"压缩包包含越界路径: {raw_name}")
        return parts

    def _safe_extract_zip(
        self,
        zip_bytes: bytes,
        destination: Path,
        *,
        require_index_html: bool = True,
    ) -> dict[str, Any]:
        if not zip_bytes:
            raise ValueError("上传的补丁包为空")
        if len(zip_bytes) > MAX_PATCH_BYTES:
            raise ValueError(f"补丁包超过最大限制 ({MAX_PATCH_BYTES // (1024 * 1024)} MB)")

        try:
            archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except zipfile.BadZipFile as exc:
            raise ValueError("无效的 ZIP 补丁包") from exc

        with archive:
            entries: list[tuple[zipfile.ZipInfo, list[str]]] = []
            for info in archive.infolist():
                if info.is_dir():
                    continue
                is_symlink = ((info.external_attr >> 16) & 0o170000) == 0o120000
                if is_symlink:
                    raise ValueError(f"补丁包不允许包含符号链接: {info.filename}")
                parts = self._validate_member_parts(info.filename)
                if not parts:
                    raise ValueError("压缩包包含非法文件名")
                entries.append((info, parts))

            if not entries:
                raise ValueError("补丁包内没有可安装的文件")

            # Strip single leading dist/ or frontend/dist/ wrapper when every entry uses it.
            if all(len(parts) > 2 and parts[0] == "frontend" and parts[1] == "dist" for _, parts in entries):
                entries = [(info, parts[2:]) for info, parts in entries]
            elif all(len(parts) > 1 and parts[0] == "dist" for _, parts in entries):
                entries = [(info, parts[1:]) for info, parts in entries]

            resolved_dest = destination.resolve()
            if resolved_dest.exists():
                shutil.rmtree(resolved_dest)
            resolved_dest.mkdir(parents=True, exist_ok=True)

            manifest: dict[str, Any] = {}
            file_count = 0
            for info, parts in entries:
                target = (resolved_dest.joinpath(*parts)).resolve()
                if not target.is_relative_to(resolved_dest):
                    raise ValueError(f"补丁包路径越界: {info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                data = archive.read(info)
                target.write_bytes(data)
                file_count += 1
                if parts == ["hot-update-manifest.json"]:
                    try:
                        parsed = json.loads(data.decode("utf-8"))
                        if isinstance(parsed, dict):
                            manifest = parsed
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        manifest = {}

            if require_index_html and not (resolved_dest / "index.html").is_file():
                shutil.rmtree(resolved_dest, ignore_errors=True)
                raise ValueError("前端补丁包缺少 index.html")

        return {
            "file_count": file_count,
            "manifest": manifest,
        }

    def _prune_old_releases(self, state: dict[str, Any]) -> None:
        keep_versions = {
            item.get("version")
            for item in state.get("frontend_history") or []
            if isinstance(item, dict) and item.get("version")
        }
        active = state.get("active_frontend")
        if isinstance(active, dict) and active.get("version"):
            keep_versions.add(active["version"])
        if not self.frontend_releases_dir.is_dir():
            return
        for child in self.frontend_releases_dir.iterdir():
            if child.is_dir() and child.name not in keep_versions:
                shutil.rmtree(child, ignore_errors=True)

    def apply_frontend_patch(
        self,
        zip_bytes: bytes,
        *,
        filename: str = "frontend-patch.zip",
        expected_sha256: str = "",
    ) -> dict[str, Any]:
        sha256 = hashlib.sha256(zip_bytes).hexdigest()
        expected = str(expected_sha256 or "").strip().lower()
        if expected and sha256.lower() != expected:
            raise ValueError("补丁包 SHA256 校验失败")

        with self._lock:
            self.frontend_releases_dir.mkdir(parents=True, exist_ok=True)
            staging_dir = self.frontend_root / "_staging"
            extracted = self._safe_extract_zip(zip_bytes, staging_dir, require_index_html=True)
            manifest = extracted["manifest"]

            manifest_version = _sanitize_version_token(str(manifest.get("version") or ""))
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            version_id = manifest_version or f"ui-{stamp}-{sha256[:8]}"
            release_dir = self.frontend_releases_dir / version_id
            if release_dir.exists():
                version_id = f"{version_id}-{sha256[:6]}"
                release_dir = self.frontend_releases_dir / version_id

            staging_dir.rename(release_dir)

            active_next = self.frontend_root / "active.next"
            if active_next.exists():
                shutil.rmtree(active_next, ignore_errors=True)
            shutil.copytree(release_dir, active_next)
            _swap_directory_windows_safe(active_next, self.frontend_active_dir)

            state = self._read_state()
            previous = state.get("active_frontend")
            history = list(state.get("frontend_history") or [])
            if isinstance(previous, dict) and previous.get("version"):
                history = [item for item in history if item.get("version") != previous.get("version")]
                history.insert(0, previous)

            state["active_frontend"] = {
                "version": version_id,
                "sha256": sha256,
                "applied_at": _now_iso(),
                "source_filename": Path(str(filename or "frontend-patch.zip")).name,
                "file_count": extracted["file_count"],
                "manifest": manifest,
            }
            state["frontend_history"] = history[:FRONTEND_HISTORY_LIMIT]
            self._prune_old_releases(state)
            self._write_state(state)

            return {
                "ok": True,
                "applied_version": version_id,
                "sha256": sha256,
                "file_count": extracted["file_count"],
                **self.get_status(),
            }

    def rollback_frontend_patch(self, target_version: str | None = None) -> dict[str, Any]:
        with self._lock:
            state = self._read_state()
            history = list(state.get("frontend_history") or [])
            requested = str(target_version or "").strip()

            if requested == "bundled" or (not requested and not history):
                if self.frontend_active_dir.exists():
                    shutil.rmtree(self.frontend_active_dir, ignore_errors=True)
                previous = state.get("active_frontend")
                if isinstance(previous, dict) and previous.get("version"):
                    history = [item for item in history if item.get("version") != previous.get("version")]
                    history.insert(0, previous)
                state["active_frontend"] = None
                state["frontend_history"] = history[:FRONTEND_HISTORY_LIMIT]
                self._prune_old_releases(state)
                self._write_state(state)
                return {
                    "ok": True,
                    "mode": "bundled",
                    "restored_version": None,
                    **self.get_status(),
                }

            chosen = None
            if requested:
                for entry in history:
                    if isinstance(entry, dict) and entry.get("version") == requested:
                        chosen = entry
                        break
                if chosen is None:
                    chosen = {"version": requested, "sha256": "", "source_filename": ""}
            elif history:
                chosen = history[0]

            if not chosen or not chosen.get("version"):
                raise ValueError("未找到可回滚的历史版本")

            version_id = str(chosen["version"])
            release_dir = self.frontend_releases_dir / version_id
            if not (release_dir / "index.html").is_file():
                raise ValueError(f"历史版本文件不存在: {version_id}")

            active_next = self.frontend_root / "active.next"
            if active_next.exists():
                shutil.rmtree(active_next, ignore_errors=True)
            shutil.copytree(release_dir, active_next)
            _swap_directory_windows_safe(active_next, self.frontend_active_dir)

            previous = state.get("active_frontend")
            remaining_history = [item for item in history if item.get("version") != version_id]
            if isinstance(previous, dict) and previous.get("version") and previous.get("version") != version_id:
                remaining_history.insert(0, previous)

            state["active_frontend"] = {
                **chosen,
                "applied_at": _now_iso(),
            }
            state["frontend_history"] = remaining_history[:FRONTEND_HISTORY_LIMIT]
            self._prune_old_releases(state)
            self._write_state(state)

            return {
                "ok": True,
                "mode": "hot_update",
                "restored_version": version_id,
                **self.get_status(),
            }

    def export_field_profile(
        self,
        db_service: Any,
        system_config: Any,
        *,
        include_secrets: bool = False,
        release: str = "source",
    ) -> dict[str, Any]:
        config_dict: dict[str, Any] = {}
        if system_config is not None and hasattr(system_config, "to_dict"):
            raw_cfg = system_config.to_dict()
            for key, value in raw_cfg.items():
                if key in LOCAL_ONLY_CONFIG_KEYS:
                    continue
                if key in REDACTED_CONFIG_KEYS and not include_secrets:
                    config_dict[key] = ""
                else:
                    config_dict[key] = value

        assignees = [_sanitize_model_dict(item) for item in _list_assignees(db_service)]
        elevators = []
        if db_service is not None and hasattr(db_service, "get_all_elevators"):
            try:
                raw_elevators = db_service.get_all_elevators(active_only=False)
            except TypeError:
                raw_elevators = db_service.get_all_elevators()
            elevators = [_sanitize_model_dict(item) for item in raw_elevators]

        return {
            "schema_version": FIELD_PROFILE_SCHEMA_VERSION,
            "exported_at": _now_iso(),
            "release": release,
            "runtime_root": str(self.runtime_root),
            "includes_secrets": bool(include_secrets),
            "system_config": config_dict,
            "assignees": assignees,
            "elevators": elevators,
        }

    def import_field_profile(
        self,
        payload: dict[str, Any],
        db_service: Any,
        system_config: Any,
        *,
        elevator_service: Any = None,
        release: str = "source",
    ) -> dict[str, Any]:
        if not isinstance(payload, dict) or payload.get("schema_version") != FIELD_PROFILE_SCHEMA_VERSION:
            raise ValueError("不支持的配置备份文件格式（schema_version 无效）")

        raw_assignees = payload.get("assignees") or []
        raw_elevators = payload.get("elevators") or []
        raw_config = payload.get("system_config") or {}
        if not isinstance(raw_assignees, list) or not isinstance(raw_elevators, list) or not isinstance(raw_config, dict):
            raise ValueError("配置备份文件内容结构无效")

        with self._lock:
            self.profile_backups_dir.mkdir(parents=True, exist_ok=True)
            backup_path = self.profile_backups_dir / f"pre-import-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
            current_snapshot = self.export_field_profile(
                db_service,
                system_config,
                include_secrets=True,
                release=release,
            )
            backup_path.write_text(
                json.dumps(current_snapshot, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            imported_assignees = 0
            for entry in raw_assignees:
                if not isinstance(entry, dict):
                    continue
                assignee = Assignee.from_dict(entry)
                if db_service is not None and hasattr(db_service, "save_assignee"):
                    db_service.save_assignee(assignee)
                    imported_assignees += 1

            imported_elevators = 0
            imported_rois = 0
            for entry in raw_elevators:
                if not isinstance(entry, dict):
                    continue
                elevator = Elevator.from_dict(entry)
                if db_service is not None and hasattr(db_service, "save_elevator"):
                    db_service.save_elevator(elevator)
                    imported_elevators += 1
                    imported_rois += len(elevator.rois or [])

            if elevator_service is not None and hasattr(elevator_service, "_elevators") and hasattr(elevator_service, "_load_elevators"):
                elevator_service._elevators.clear()
                elevator_service._load_elevators()

            updated_config_keys: list[str] = []
            if system_config is not None:
                allowed_fields = {f.name for f in dataclass_fields(type(system_config))}
                for key, value in raw_config.items():
                    if key in LOCAL_ONLY_CONFIG_KEYS or key not in allowed_fields:
                        continue
                    if key in REDACTED_CONFIG_KEYS and not str(value or "").strip():
                        continue
                    setattr(system_config, key, value)
                    updated_config_keys.append(key)
                if hasattr(system_config, "updated_at"):
                    system_config.updated_at = datetime.now()
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                if hasattr(system_config, "save"):
                    system_config.save(str(self.config_path))
                elif hasattr(system_config, "to_json"):
                    self.config_path.write_text(system_config.to_json(), encoding="utf-8")

            state = self._read_state()
            state["last_backup_path"] = str(backup_path)
            self._write_state(state)

            return {
                "ok": True,
                "backup_path": str(backup_path),
                "imported_elevators": imported_elevators,
                "imported_rois": imported_rois,
                "imported_assignees": imported_assignees,
                "updated_config_keys": updated_config_keys,
            }


def _sanitize_model_dict(item: Any) -> dict[str, Any]:
    if hasattr(item, "to_dict"):
        return item.to_dict()
    if isinstance(item, dict):
        return dict(item)
    return {}
