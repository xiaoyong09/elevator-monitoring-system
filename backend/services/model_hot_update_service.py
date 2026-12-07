"""Phase 3: Hot-swappable AI ONNX model registry, SHA256 verification & rollback."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any


MODEL_SLOTS = ("person", "smoking", "ebike")
MAX_MODEL_UPLOAD_BYTES = 128 * 1024 * 1024


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelHotUpdateService:
    """Manages verified .onnx AI model uploads, active pointers, and single-click rollback."""

    def __init__(self, runtime_root: Path | str, *, resource_root: Path | str | None = None):
        self.runtime_root = Path(runtime_root)
        self.resource_root = Path(resource_root) if resource_root else self.runtime_root
        self.models_dir = self.runtime_root / "data" / "models"
        self.manifest_path = self.models_dir / "manifest.json"
        self._lock = threading.Lock()

    def _bundled_defaults(self) -> dict[str, Path]:
        base = self.resource_root / "assets" / "models"
        return {
            "person": base / "yolov8n.onnx",
            "smoking": base / "smoking" / "smoking.onnx",
            "ebike": base / "yolov8n.onnx",
        }

    def _read_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.is_file():
            return {"slots": {}}
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("slots"), dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return {"slots": {}}

    def _write_manifest(self, manifest: dict[str, Any]) -> None:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.models_dir,
            prefix=".manifest-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
            tmp_name = fh.name
        os.replace(tmp_name, self.manifest_path)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            manifest = self._read_manifest()
        defaults = self._bundled_defaults()
        slots_out: list[dict[str, Any]] = []

        for slot in MODEL_SLOTS:
            entry = manifest["slots"].get(slot) or {}
            custom_path = Path(entry["active_path"]) if entry.get("active_path") else None
            is_custom = bool(custom_path and custom_path.is_file())
            active_path = custom_path if is_custom else defaults[slot]
            exists = active_path.is_file()
            slots_out.append(
                {
                    "slot": slot,
                    "source": "hot_updated" if is_custom else "bundled",
                    "version": entry.get("version") if is_custom else "bundled",
                    "path": str(active_path),
                    "exists": exists,
                    "size_bytes": active_path.stat().st_size if exists else 0,
                    "sha256": entry.get("sha256") if is_custom else (_file_sha256(active_path) if exists else ""),
                    "updated_at": entry.get("updated_at", "") if is_custom else "",
                    "can_rollback": is_custom,
                }
            )

        return {"models_dir": str(self.models_dir), "slots": slots_out}

    def upload_model(
        self,
        slot: str,
        filename: str,
        content_bytes: bytes,
        *,
        expected_sha256: str = "",
    ) -> dict[str, Any]:
        clean_slot = str(slot or "").strip().lower()
        if clean_slot not in MODEL_SLOTS:
            raise ValueError(f"unsupported_model_slot:{clean_slot}")
        if not str(filename or "").lower().endswith(".onnx"):
            raise ValueError("invalid_model_extension_must_be_onnx")
        if not content_bytes:
            raise ValueError("empty_model_file")
        if len(content_bytes) > MAX_MODEL_UPLOAD_BYTES:
            raise ValueError("model_too_large_max_128mb")

        actual_sha = hashlib.sha256(content_bytes).hexdigest()
        clean_expected = str(expected_sha256 or "").strip().lower()
        if clean_expected and clean_expected != actual_sha:
            raise ValueError(f"sha256_mismatch:expected={clean_expected}:actual={actual_sha}")

        with self._lock:
            slot_dir = self.models_dir / clean_slot
            slot_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            target_file = slot_dir / f"{clean_slot}-{stamp}.onnx"
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=slot_dir,
                prefix=f".{clean_slot}-",
                suffix=".tmp",
                delete=False,
            ) as fh:
                fh.write(content_bytes)
                tmp_name = fh.name
            os.replace(tmp_name, target_file)

            manifest = self._read_manifest()
            prev = manifest["slots"].get(clean_slot) or {}
            prev_active = prev.get("active_path", "")
            manifest["slots"][clean_slot] = {
                "active_path": str(target_file),
                "previous_path": prev_active,
                "version": stamp,
                "sha256": actual_sha,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
            self._write_manifest(manifest)
            keep_names = {target_file.name}
            if prev_active:
                keep_names.add(Path(prev_active).name)
            for stale in slot_dir.glob(f"{clean_slot}-*.onnx"):
                if stale.name not in keep_names:
                    try:
                        stale.unlink()
                    except OSError:
                        pass

        return {
            "slot": clean_slot,
            "version": stamp,
            "sha256": actual_sha,
            "size_bytes": len(content_bytes),
            "path": str(target_file),
        }

    def rollback_model(self, slot: str) -> dict[str, Any]:
        clean_slot = str(slot or "").strip().lower()
        if clean_slot not in MODEL_SLOTS:
            raise ValueError(f"unsupported_model_slot:{clean_slot}")

        with self._lock:
            manifest = self._read_manifest()
            manifest["slots"].pop(clean_slot, None)
            self._write_manifest(manifest)
        return {"slot": clean_slot, "restored": "bundled"}
