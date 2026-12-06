from __future__ import annotations

from datetime import datetime
import json
from io import BytesIO
from pathlib import Path
from typing import Any
import zipfile

from .audit_service import read_audit_events


class AlarmEvidencePackageService:
    def __init__(
        self,
        alarm_service,
        *,
        work_order_service=None,
        system_config=None,
    ):
        self.alarm_service = alarm_service
        self.work_order_service = work_order_service
        self.system_config = system_config

    def export_alarm_package(self, alarm_id: str) -> bytes:
        alarm = self.alarm_service.get_alarm(alarm_id)
        if alarm is None:
            raise LookupError("alarm_not_found")

        alarm_payload = alarm.to_dict()
        work_order_payload = self._get_related_work_order(alarm.id)
        audit_events = self._get_audit_events(alarm.id)
        exported_at = datetime.now().isoformat()
        evidence_bundle = self._collect_evidence_bundle(alarm)

        buffer = BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
            self._write_evidence_archive_entries(archive, evidence_bundle)

            summary = {
                "alarm": alarm_payload,
                "snapshot_capture": alarm_payload.get("extra_data", {}).get("snapshot_capture") or {},
                "evidence_capture": alarm_payload.get("extra_data", {}).get("evidence_capture") or {},
                "detection_snapshot": alarm_payload.get("extra_data", {}).get("detection_snapshot") or {},
                "work_order": work_order_payload,
                "audit_events": audit_events,
                "audit_event_count": len(audit_events),
                "evidence_files": evidence_bundle["items"],
                "exported_at": exported_at,
            }
            archive.writestr(
                "alarm-summary.json",
                json.dumps(summary, ensure_ascii=False, indent=2),
            )
            archive.writestr("alarm-summary.md", self._render_summary_markdown(summary))
            archive.writestr(
                "audit-events.json",
                json.dumps(audit_events, ensure_ascii=False, indent=2),
            )
            if work_order_payload is not None:
                archive.writestr(
                    "work-order.json",
                    json.dumps(work_order_payload, ensure_ascii=False, indent=2),
                )

        return buffer.getvalue()

    def _write_evidence_archive_entries(self, archive: zipfile.ZipFile, evidence_bundle: dict[str, Any]) -> None:
        items_by_archive_path: dict[str, list[dict[str, str]]] = {}
        for item in evidence_bundle["items"]:
            package_path = item.get("package_path") or ""
            if package_path:
                items_by_archive_path.setdefault(package_path, []).append(item)

        for archive_path, file_path in evidence_bundle["archive_entries"]:
            try:
                archive.write(file_path, arcname=archive_path)
            except Exception as exc:
                for item in items_by_archive_path.get(archive_path, []):
                    item["status"] = "failed"
                    item["error"] = str(exc)

    def _get_related_work_order(self, alarm_id: str) -> dict[str, Any] | None:
        if self.work_order_service is None:
            return None

        work_orders = self.work_order_service.get_work_orders(limit=1, alarm_id=alarm_id)
        if not work_orders:
            return None
        return self.work_order_service.serialize_work_order(work_orders[0])

    def _get_audit_events(self, alarm_id: str) -> list[dict[str, Any]]:
        if self.system_config is None:
            return []
        return read_audit_events(
            self.system_config,
            limit=200,
            resource_type="alarm",
            resource_id=alarm_id,
        )

    def _collect_evidence_bundle(self, alarm) -> dict[str, Any]:
        archive_entries: list[tuple[str, Path]] = []
        items: list[dict[str, str]] = []
        packaged_by_path: dict[str, str] = {}
        used_archive_paths: set[str] = set()
        seen_references: set[str] = set()

        for reference in self._iter_evidence_references(alarm):
            if reference in seen_references:
                continue
            seen_references.add(reference)

            if not self._is_local_evidence_reference(reference) or self._is_external_absolute_reference(reference):
                items.append(
                    {
                        "source_path": reference,
                        "package_path": "",
                        "status": "external",
                    }
                )
                continue

            resolved_path = self._resolve_evidence_file(reference)
            if resolved_path is None or not resolved_path.exists():
                items.append(
                    {
                        "source_path": reference,
                        "package_path": "",
                        "status": "missing",
                    }
                )
                continue

            resolved_key = str(resolved_path)
            archive_path = packaged_by_path.get(resolved_key)
            if not archive_path:
                archive_path = self._unique_archive_path(
                    self._build_evidence_archive_path(reference),
                    used_archive_paths,
                )
                used_archive_paths.add(archive_path)
                packaged_by_path[resolved_key] = archive_path
                archive_entries.append((archive_path, resolved_path))

            items.append(
                {
                    "source_path": reference,
                    "package_path": archive_path,
                    "status": "packaged",
                }
            )

        return {
            "archive_entries": archive_entries,
            "items": items,
        }

    def _iter_evidence_references(self, alarm) -> list[str]:
        references = self._normalize_string_list(getattr(alarm, "images", None))
        extra_data = getattr(alarm, "extra_data", {}) or {}

        snapshot_capture = extra_data.get("snapshot_capture")
        if isinstance(snapshot_capture, dict):
            for key in ("path", "image_path", "snapshot_path"):
                value = str(snapshot_capture.get(key) or "").strip()
                if value and value not in references:
                    references.append(value)

        for item in extra_data.get("evidence_frames") or []:
            if not isinstance(item, dict):
                continue
            value = str(item.get("path") or "").strip()
            if value and value not in references:
                references.append(value)

        detection_snapshot = extra_data.get("detection_snapshot")
        if isinstance(detection_snapshot, dict):
            for key in ("path", "image_path", "snapshot_path"):
                value = str(detection_snapshot.get(key) or "").strip()
                if value and value not in references:
                    references.append(value)

        return references

    def _normalize_string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item or "").strip()]

    def _is_local_evidence_reference(self, value: str) -> bool:
        text = str(value or "").strip()
        if not text:
            return False
        lowered = text.lower()
        return "://" not in lowered and not lowered.startswith("data:")

    def _evidence_roots(self) -> list[Path]:
        runtime_root = Path(self.alarm_service.db.db_path).resolve(strict=False).parent.parent
        roots = [runtime_root, runtime_root.parent, runtime_root.parent.parent]
        unique_roots: list[Path] = []
        seen_roots: set[str] = set()
        for root in roots:
            resolved = root.resolve(strict=False)
            root_key = str(resolved).casefold()
            if root_key in seen_roots:
                continue
            seen_roots.add(root_key)
            unique_roots.append(resolved)
        return unique_roots

    def _is_path_within_roots(self, path: Path, roots: list[Path]) -> bool:
        resolved_path = path.resolve(strict=False)
        for root in roots:
            resolved_root = root.resolve(strict=False)
            try:
                resolved_path.relative_to(resolved_root)
                return True
            except ValueError:
                continue
        return False

    def _is_external_absolute_reference(self, reference: str) -> bool:
        text = str(reference or "").strip()
        if not text or not self._is_local_evidence_reference(text):
            return False

        candidate = Path(text)
        return candidate.is_absolute() and not self._is_path_within_roots(candidate, self._evidence_roots())

    def _resolve_evidence_file(self, reference: str) -> Path | None:
        text = str(reference or "").strip()
        if not self._is_local_evidence_reference(text):
            return None

        candidate = Path(text)
        if candidate.is_absolute():
            resolved_candidate = candidate.resolve(strict=False)
            if self._is_path_within_roots(resolved_candidate, self._evidence_roots()):
                return resolved_candidate
            return None

        for root in self._evidence_roots():
            resolved = (root / candidate).resolve(strict=False)
            if not self._is_path_within_roots(resolved, [root]):
                continue
            if resolved.exists():
                return resolved
        return None

    def _build_evidence_archive_path(self, reference: str) -> str:
        text = str(reference or "").strip().replace("\\", "/")
        raw_parts = [part for part in text.split("/") if part and part not in {".", ".."}]
        if raw_parts and raw_parts[0].endswith(":"):
            raw_parts = raw_parts[1:]
        if not raw_parts:
            raw_parts = ["evidence-file"]
        if raw_parts[0].lower() != "evidence":
            raw_parts = ["evidence", *raw_parts]
        return "/".join(raw_parts)

    def _unique_archive_path(self, archive_path: str, used_archive_paths: set[str]) -> str:
        if archive_path not in used_archive_paths:
            return archive_path

        path = Path(archive_path)
        stem = path.stem or "evidence-file"
        suffix = path.suffix
        parent = str(path.parent).replace("\\", "/")
        counter = 2
        while True:
            candidate_name = f"{stem}-{counter}{suffix}"
            candidate = f"{parent}/{candidate_name}" if parent and parent != "." else candidate_name
            if candidate not in used_archive_paths:
                return candidate
            counter += 1

    def _render_summary_markdown(self, summary: dict[str, Any]) -> str:
        alarm = summary.get("alarm") or {}
        work_order = summary.get("work_order") or {}
        evidence_files = summary.get("evidence_files") or []
        audit_events = summary.get("audit_events") or []

        lines = [
            "# 告警证据包",
            "",
            "## 告警信息",
            "",
            f"- 告警编号：{alarm.get('id') or '-'}",
            f"- 电梯：{alarm.get('elevator_name') or '-'}",
            f"- 类型：{self._alarm_type_label(alarm.get('alarm_type'))}",
            f"- 状态：{self._alarm_status_label(alarm.get('status'))}",
            f"- 位置：{alarm.get('location') or '-'}",
            f"- 发生时间：{alarm.get('occurred_at') or '-'}",
            f"- 导出时间：{summary.get('exported_at') or '-'}",
            "",
            "## 证据文件",
            "",
        ]

        if evidence_files:
            for item in evidence_files:
                lines.append(
                    f"- {self._evidence_status_label(item.get('status'))}：{item.get('source_path') or '-'}"
                    + (f" → {item.get('package_path')}" if item.get("package_path") else "")
                )
        else:
            lines.append("- 暂无")

        lines.extend(
            [
                "",
                "## 工单信息",
                "",
                f"- 工单编号：{work_order.get('id') or '-'}",
                f"- 状态：{self._work_order_status_label(work_order.get('status'))}",
                f"- 责任人：{work_order.get('assignee_name') or '-'}",
                f"- 备注：{work_order.get('notes') or '-'}",
                "",
                "## 操作时间线",
                "",
            ]
        )

        if audit_events:
            for item in audit_events[:10]:
                lines.append(f"- {item.get('timestamp') or '-'} {item.get('action') or '-'}")
        else:
            lines.append("- 暂无")

        lines.append("")
        return "\n".join(lines)

    def _alarm_type_label(self, value: Any) -> str:
        return {
            "trap": "困人",
            "door_block": "挡门",
            "door_cycle": "频繁开关门",
            "system": "系统",
            "offline": "离线",
            "other": "其他",
        }.get(str(value or ""), str(value or "-"))

    def _alarm_status_label(self, value: Any) -> str:
        return {
            "pending": "待处理",
            "handling": "处理中",
            "resolved": "已解决",
            "closed": "已关闭",
        }.get(str(value or ""), str(value or "-"))

    def _work_order_status_label(self, value: Any) -> str:
        return {
            "open": "待闭环",
            "pending": "待派发",
            "notified": "已通知",
            "handling": "处理中",
            "resolved": "已解决",
            "closed": "已关闭",
        }.get(str(value or ""), str(value or "-"))

    def _evidence_status_label(self, value: Any) -> str:
        return {
            "packaged": "已打包",
            "missing": "缺失",
            "external": "外部路径",
            "failed": "打包失败",
        }.get(str(value or ""), str(value or "-"))
