from __future__ import annotations

import json
import re
from io import BytesIO
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any
import zipfile

from scripts.validation_summary import summarize_manifest


KNOWN_REVIEW_STATUSES = {"pending", "confirmed", "excluded"}

DEFAULT_MANIFEST = {
    "site_name": "",
    "captured_at": "",
    "notes": "",
    "reviewer": "",
    "samples": [],
}


class ValidationWorkbenchService:
    """File-backed validation manifest helper for field test evidence."""

    _SAFE_NAME = re.compile(r"^[\w\u4e00-\u9fff-]+$", re.UNICODE)

    def __init__(self, validation_root: str | Path):
        self.validation_root = Path(validation_root).resolve()
        self.validation_root.mkdir(parents=True, exist_ok=True)

    def resolve_manifest_path(self, manifest_name: str) -> Path:
        name = str(manifest_name or "").strip()
        if not self._SAFE_NAME.fullmatch(name):
            raise ValueError("清单名称只能包含中文、字母、数字、下划线或短横线")
        return self.validation_root / f"{name}.json"

    def get_manifest(self, manifest_name: str) -> dict[str, Any]:
        path = self.resolve_manifest_path(manifest_name)
        if path.exists():
            manifest = json.loads(path.read_text(encoding="utf-8"))
        else:
            manifest = deepcopy(DEFAULT_MANIFEST)
            path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        return {
            "manifest_name": manifest_name,
            "manifest": manifest,
            "summary": summarize_manifest(manifest, manifest_path=path),
        }

    def list_manifests(self) -> dict[str, Any]:
        names = sorted(path.stem for path in self.validation_root.glob("*.json") if path.is_file())
        if "default" not in names:
            names.insert(0, "default")
        return {"manifests": names}

    def save_manifest(self, manifest_name: str, manifest: dict[str, Any]) -> dict[str, Any]:
        path = self.resolve_manifest_path(manifest_name)
        normalized = self._normalize_manifest(manifest)
        path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.get_manifest(manifest_name)

    def summarize(self, manifest_name: str, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
        path = self.resolve_manifest_path(manifest_name)
        target_manifest = self._normalize_manifest(manifest) if manifest is not None else self.get_manifest(manifest_name)["manifest"]
        return {
            "manifest_name": manifest_name,
            "summary": summarize_manifest(target_manifest, manifest_path=path),
        }

    def export_manifest(self, manifest_name: str) -> dict[str, Any]:
        payload = self.get_manifest(manifest_name)
        return {
            "manifest_name": payload["manifest_name"],
            "exported_at": datetime.now().isoformat(),
            "manifest": payload["manifest"],
            "summary": payload["summary"],
        }

    def export_evidence_index(self, manifest_name: str) -> dict[str, Any]:
        payload = self.get_manifest(manifest_name)
        manifest = payload["manifest"]
        evidence_bundle = self._collect_evidence_bundle(manifest)
        items = [
            self._evidence_index_item(sample, evidence_bundle["items_by_index"][index])
            for index, sample in enumerate(manifest.get("samples", []))
        ]
        return {
            "manifest_name": manifest_name,
            "site_name": manifest.get("site_name") or "",
            "captured_at": manifest.get("captured_at") or "",
            "reviewer": manifest.get("reviewer") or "",
            "generated_at": datetime.now().isoformat(),
            "items": items,
            "markdown": self._render_evidence_index_markdown(manifest_name, manifest, items),
        }

    def export_acceptance_package(self, manifest_name: str) -> bytes:
        export_payload = self.export_manifest(manifest_name)
        report = self.export_markdown_report(manifest_name)
        evidence_index = self.export_evidence_index(manifest_name)
        evidence_bundle = self._collect_evidence_bundle(export_payload["manifest"])
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(f"{manifest_name}-验收报告.md", report)
            archive.writestr(
                f"{manifest_name}-验收数据.json",
                json.dumps(export_payload, ensure_ascii=False, indent=2),
            )
            archive.writestr(f"{manifest_name}-证据索引.md", evidence_index["markdown"])
            archive.writestr(
                f"{manifest_name}-证据索引数据.json",
                json.dumps(
                    {key: value for key, value in evidence_index.items() if key != "markdown"},
                    ensure_ascii=False,
                    indent=2,
                ),
            )
            for archive_path, file_path in evidence_bundle["archive_entries"]:
                archive.write(file_path, arcname=archive_path)
        return buffer.getvalue()

    def export_markdown_report(self, manifest_name: str) -> str:
        payload = self.get_manifest(manifest_name)
        manifest = payload["manifest"]
        summary = payload["summary"]
        overall = summary.get("overall", {})
        review_counts = summary.get("review_counts", {})
        warning = overall.get("sample_warning")
        lines = [
            f"# 识别验收报告：{manifest_name}",
            "",
            "## 清单信息",
            "",
            f"- 站点名称：{manifest.get('site_name') or '-'}",
            f"- 采集日期：{manifest.get('captured_at') or '-'}",
            f"- 复核人：{manifest.get('reviewer') or '-'}",
            f"- 备注：{manifest.get('notes') or '-'}",
            f"- 导出时间：{datetime.now().isoformat()}",
            "",
            "## 统计汇总",
            "",
            "| 指标 | 数值 |",
            "| --- | --- |",
            f"| 总样本 | {overall.get('total_samples', 0)} |",
            f"| 正样本 | {overall.get('positive_sample_count', 0)} |",
            f"| 负样本 | {overall.get('negative_sample_count', 0)} |",
            f"| 准确率 | {self._format_report_rate(overall.get('accuracy'))} |",
            f"| 召回率 | {self._format_report_rate(overall.get('recall'))} |",
            f"| 精确率 | {self._format_report_rate(overall.get('precision'))} |",
            f"| 误报率 | {self._format_report_rate(overall.get('false_positive_rate'))} |",
            f"| 漏报率 | {self._format_report_rate(overall.get('false_negative_rate'))} |",
            f"| 已确认样本 | {review_counts.get('confirmed', 0)} |",
            f"| 待复核样本 | {review_counts.get('pending', 0)} |",
            f"| 已排除样本 | {review_counts.get('excluded', 0)} |",
            "",
        ]

        if warning:
            lines.extend(["## 注意事项", "", self._localize_sample_warning(str(warning)), ""])

        lines.extend(
            [
                "## 样本明细",
                "",
                "| 样本编号 | 复核状态 | 复核人 | 复核时间 | 告警类型 | 来源 | 人工标注 | 系统输出 | 告警编号 | 备注 |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for sample in manifest.get("samples", []):
            lines.append(
                "| "
                + " | ".join(
                    [
                        self._markdown_cell(sample.get("sample_id")),
                        self._markdown_cell(self._review_status_label(sample.get("review_status"))),
                        self._markdown_cell(sample.get("reviewer")),
                        self._markdown_cell(sample.get("reviewed_at")),
                        self._markdown_cell(self._alarm_type_label(sample.get("alarm_type"))),
                        self._markdown_cell(sample.get("source")),
                        self._markdown_cell(self._boolean_label(sample.get("expected"))),
                        self._markdown_cell(self._boolean_label(sample.get("predicted"))),
                        self._markdown_cell(sample.get("alarm_id")),
                        self._markdown_cell(sample.get("notes")),
                    ]
                )
                + " |"
            )

        lines.extend(
            [
                "",
                "## 说明",
                "",
                "小样本统计仅作为现场联调证据，不作为正式识别率结论。",
                "",
            ]
        )
        return "\n".join(lines)

    def append_alarm_sample(self, manifest_name: str, alarm: Any) -> dict[str, Any]:
        payload = self.get_manifest(manifest_name)
        manifest = payload["manifest"]
        manifest["samples"].append(self._sample_from_alarm(alarm, manifest["samples"]))
        return self.save_manifest(manifest_name, manifest)

    def record_alarm_feedback(
        self,
        manifest_name: str,
        alarm: Any,
        *,
        expected: bool,
        reviewer: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        """Persist a reviewed alarm as a labelled field sample for later evaluation."""
        payload = self.get_manifest(manifest_name)
        manifest = payload["manifest"]
        alarm_id = str(getattr(alarm, "id", "") or "")
        sample = next((item for item in manifest["samples"] if item.get("alarm_id") == alarm_id), None)
        if sample is None:
            sample = self._sample_from_alarm(alarm, manifest["samples"])
            manifest["samples"].append(sample)
        sample["expected"] = bool(expected)
        sample["predicted"] = True
        sample["review_status"] = "confirmed" if expected else "excluded"
        sample["reviewer"] = str(reviewer or "")
        sample["reviewed_at"] = datetime.now().isoformat()
        if notes:
            sample["notes"] = "; ".join(part for part in [sample.get("notes", ""), str(notes)] if part)
        return self.save_manifest(manifest_name, manifest)

    def get_elevator_feedback_quality(self, manifest_name: str, elevator_id: str) -> dict[str, Any]:
        samples = self.get_manifest(manifest_name)["manifest"].get("samples", [])
        relevant = [item for item in samples if str(item.get("elevator_id") or "") == str(elevator_id)]
        labelled = [item for item in relevant if item.get("expected") in {True, False}]
        by_type: dict[str, dict[str, int]] = {}
        for item in labelled:
            alarm_type = str(item.get("alarm_type") or "other")
            bucket = by_type.setdefault(alarm_type, {"total": 0, "true_alarms": 0, "false_alarms": 0, "unconfirmed": 0})
            bucket["total"] += 1
            if item.get("expected") is True:
                bucket["true_alarms"] += 1
            else:
                bucket["false_alarms"] += 1
        confirmed = sum(1 for item in relevant if item.get("review_status") == "confirmed")
        excluded = sum(1 for item in relevant if item.get("review_status") == "excluded")
        pending = sum(1 for item in relevant if item.get("review_status") == "pending")
        return {
            "elevator_id": str(elevator_id),
            "sample_count": len(relevant),
            "labelled_count": len(labelled),
            "confirmed_count": confirmed,
            "false_alarm_count": excluded,
            "pending_count": pending,
            "false_positive_rate": round(excluded / len(labelled), 4) if labelled else None,
            "sample_sufficient": len(labelled) >= 10,
            "by_alarm_type": by_type,
        }

    def _normalize_manifest(self, manifest: dict[str, Any] | None) -> dict[str, Any]:
        source = manifest if isinstance(manifest, dict) else {}
        normalized = deepcopy(DEFAULT_MANIFEST)
        normalized["site_name"] = str(source.get("site_name") or "")
        normalized["captured_at"] = str(source.get("captured_at") or "")
        normalized["notes"] = str(source.get("notes") or "")
        normalized["reviewer"] = str(source.get("reviewer") or "")
        normalized["samples"] = [
            self._normalize_sample(item)
            for item in source.get("samples", [])
            if isinstance(item, dict)
        ]
        return normalized

    def _normalize_sample(self, sample: dict[str, Any]) -> dict[str, Any]:
        normalized = {
            "sample_id": str(sample.get("sample_id") or ""),
            "alarm_type": str(sample.get("alarm_type") or "trap"),
            "source": str(sample.get("source") or ""),
            "expected": sample.get("expected"),
            "predicted": sample.get("predicted"),
            "review_status": self._normalize_review_status(sample),
            "reviewer": str(sample.get("reviewer") or ""),
            "reviewed_at": str(sample.get("reviewed_at") or ""),
            "evidence_images": self._normalize_string_list(sample.get("evidence_images")),
            "notes": str(sample.get("notes") or ""),
        }
        for key in ("alarm_id", "elevator_id", "elevator_name", "occurred_at"):
            if key in sample:
                normalized[key] = str(sample.get(key) or "")
        return normalized

    def _sample_from_alarm(self, alarm: Any, existing_samples: list[dict[str, Any]]) -> dict[str, Any]:
        alarm_id = str(getattr(alarm, "id", "") or "")
        alarm_type = getattr(alarm, "alarm_type", "other")
        alarm_type_value = getattr(alarm_type, "value", alarm_type)
        occurred_at = getattr(alarm, "occurred_at", None)
        occurred_at_text = occurred_at.isoformat() if hasattr(occurred_at, "isoformat") else str(occurred_at or "")
        images = getattr(alarm, "images", None) or []
        source = str(images[0]) if images else ""
        elevator_name = str(getattr(alarm, "elevator_name", "") or "")
        location = str(getattr(alarm, "location", "") or "")
        description = str(getattr(alarm, "description", "") or "")
        notes_parts = [
            f"elevator={elevator_name}" if elevator_name else "",
            f"occurred_at={occurred_at_text}" if occurred_at_text else "",
            f"location={location}" if location else "",
            description,
        ]

        return {
            "sample_id": self._unique_sample_id(f"alarm-{alarm_id}", existing_samples),
            "alarm_type": str(alarm_type_value or "other"),
            "source": source,
            "expected": True,
            "predicted": True,
            "review_status": "pending",
            "reviewer": "",
            "reviewed_at": "",
            "evidence_images": [str(item) for item in images],
            "notes": "; ".join(part for part in notes_parts if part),
            "alarm_id": alarm_id,
            "elevator_id": str(getattr(alarm, "elevator_id", "") or ""),
            "elevator_name": elevator_name,
            "occurred_at": occurred_at_text,
        }

    def _unique_sample_id(self, base_id: str, existing_samples: list[dict[str, Any]]) -> str:
        candidate = str(base_id or "alarm-sample")
        existing_ids = {str(sample.get("sample_id") or "") for sample in existing_samples}
        if candidate not in existing_ids:
            return candidate

        suffix = 2
        while f"{candidate}-{suffix}" in existing_ids:
            suffix += 1
        return f"{candidate}-{suffix}"

    def _format_report_rate(self, value: Any) -> str:
        if not isinstance(value, (int, float)):
            return "样本不足"
        return f"{round(value * 1000) / 10}%"

    def _evidence_index_item(self, sample: dict[str, Any], evidence_files: list[dict[str, str]] | None = None) -> dict[str, Any]:
        return {
            "sample_id": str(sample.get("sample_id") or ""),
            "alarm_id": str(sample.get("alarm_id") or ""),
            "alarm_type": str(sample.get("alarm_type") or ""),
            "source": str(sample.get("source") or ""),
            "review_status": str(sample.get("review_status") or ""),
            "reviewer": str(sample.get("reviewer") or ""),
            "reviewed_at": str(sample.get("reviewed_at") or ""),
            "evidence_images": self._normalize_string_list(sample.get("evidence_images")),
            "evidence_files": evidence_files or [],
            "notes": str(sample.get("notes") or ""),
        }

    def _render_evidence_index_markdown(
        self,
        manifest_name: str,
        manifest: dict[str, Any],
        items: list[dict[str, Any]],
    ) -> str:
        lines = [
            f"# 证据索引：{manifest_name}",
            "",
            f"- 站点名称：{manifest.get('site_name') or '-'}",
            f"- 采集日期：{manifest.get('captured_at') or '-'}",
            f"- 复核人：{manifest.get('reviewer') or '-'}",
            f"- 生成时间：{datetime.now().isoformat()}",
            "",
            "| 样本编号 | 告警编号 | 来源 | 证据图片 | 复核状态 | 复核人 | 复核时间 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for item in items:
            lines.append(
                "| "
                + " | ".join(
                    [
                        self._markdown_cell(item["sample_id"]),
                        self._markdown_cell(item["alarm_id"]),
                        self._markdown_cell(item["source"]),
                        self._markdown_cell(", ".join(item["evidence_images"])),
                        self._markdown_cell(self._review_status_label(item["review_status"])),
                        self._markdown_cell(item["reviewer"]),
                        self._markdown_cell(item["reviewed_at"]),
                    ]
                )
                + " |"
            )
        lines.append("")
        return "\n".join(lines)

    def _normalize_review_status(self, sample: dict[str, Any]) -> str:
        if "review_status" not in sample:
            return "confirmed"
        status = str(sample.get("review_status") or "").strip()
        if status in KNOWN_REVIEW_STATUSES:
            return status
        return "pending"

    def _normalize_string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if str(item or "")]

    def _markdown_cell(self, value: Any) -> str:
        if value is None:
            return ""
        text = str(value)
        return text.replace("|", "\\|").replace("\n", " ").replace("\r", " ")

    def _review_status_label(self, value: Any) -> str:
        return {
            "pending": "待复核",
            "confirmed": "已确认",
            "excluded": "已排除",
        }.get(str(value or ""), str(value or ""))

    def _alarm_type_label(self, value: Any) -> str:
        return {
            "trap": "困人",
            "door_block": "挡门",
            "door_cycle": "频繁开关门",
            "offline": "离线",
            "system": "系统",
            "other": "其他",
        }.get(str(value or ""), str(value or ""))

    def _boolean_label(self, value: Any) -> str:
        if value is True:
            return "是"
        if value is False:
            return "否"
        return str(value or "")

    def _localize_sample_warning(self, value: str) -> str:
        text = str(value or "")
        parts: list[str] = []
        patterns = [
            (r"total sample count is below\s+(\d+)", lambda match: f"总样本数少于 {match.group(1)} 条"),
            (r"positive sample count is below\s+(\d+)", lambda match: f"正样本少于 {match.group(1)} 条"),
            (r"negative sample count is below\s+(\d+)", lambda match: f"负样本少于 {match.group(1)} 条"),
            (r"do not treat these rates as field recognition claims", lambda _match: "当前统计仅用于现场联调参考，不作为正式识别率结论"),
        ]
        for pattern, render in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                parts.append(render(match))
        if parts:
            return "；".join(parts)
        if re.search(r"[A-Za-z]", text):
            return "样本数量或复核信息不足，当前统计仅用于现场联调参考"
        return text

    def _collect_evidence_bundle(self, manifest: dict[str, Any]) -> dict[str, Any]:
        archive_entries: list[tuple[str, Path]] = []
        items_by_index: list[list[dict[str, str]]] = []
        packaged_by_path: dict[str, str] = {}
        used_archive_paths: set[str] = set()

        for sample in manifest.get("samples", []):
            sample_entries: list[dict[str, str]] = []
            seen_references: set[str] = set()
            for reference in self._iter_evidence_references(sample):
                if reference in seen_references:
                    continue
                seen_references.add(reference)

                resolved_path = self._resolve_evidence_file(reference)
                if resolved_path is None or not resolved_path.exists():
                    sample_entries.append(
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

                sample_entries.append(
                    {
                        "source_path": reference,
                        "package_path": archive_path,
                        "status": "packaged",
                    }
                )

            items_by_index.append(sample_entries)

        return {
            "archive_entries": archive_entries,
            "items_by_index": items_by_index,
        }

    def _iter_evidence_references(self, sample: dict[str, Any]) -> list[str]:
        references = self._normalize_string_list(sample.get("evidence_images"))
        source = str(sample.get("source") or "").strip()
        if source and self._is_local_evidence_reference(source) and source not in references:
            references.append(source)
        return references

    def _is_local_evidence_reference(self, value: str) -> bool:
        text = str(value or "").strip()
        if not text:
            return False
        lowered = text.lower()
        return "://" not in lowered and not lowered.startswith("data:")

    def _resolve_evidence_file(self, reference: str) -> Path | None:
        text = str(reference or "").strip()
        if not self._is_local_evidence_reference(text):
            return None

        candidate = Path(text)
        if candidate.is_absolute():
            return candidate.resolve()

        roots = [self.validation_root, self.validation_root.parent, self.validation_root.parent.parent]
        seen_roots: set[str] = set()
        for root in roots:
            root_key = str(root.resolve())
            if root_key in seen_roots:
                continue
            seen_roots.add(root_key)
            resolved = (root / candidate).resolve()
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
