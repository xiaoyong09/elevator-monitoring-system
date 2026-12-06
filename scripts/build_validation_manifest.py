#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable


DEFAULT_ALARM_TYPES = {"trap", "door_block"}

FIELD_FEEDBACK_REVIEW_METADATA = {
    "door_block": {
        "review_tags": [
            "field_feedback:door_block_false_positive",
            "door_reflection",
            "multi_person_exit",
            "stream_delay",
        ],
        "field_review_checklist": [
            "标注是否为多人正常出梯而非真实挡门。",
            "记录门 ROI 是否被人影、轿厢反光或延迟画面持续抬高方差。",
            "记录门区无人流后到报警之间的安静确认时长。",
        ],
    },
    "trap": {
        "review_tags": [
            "field_feedback:trap_false_negative",
            "cabin_reflection",
            "flow_threshold",
            "closed_door_static_person",
        ],
        "field_review_checklist": [
            "标注闭门后轿厢内是否仍有人。",
            "记录反光是否让 flow_mag 持续超过光流阈值。",
            "记录状态是否停留在 RUNNING 而没有进入 SUSPECT 计时。",
        ],
    },
}


def _field_review_metadata(alarm_type: str) -> dict:
    metadata = FIELD_FEEDBACK_REVIEW_METADATA.get(str(alarm_type or ""))
    if not metadata:
        return {"review_tags": [], "field_review_checklist": []}
    return {
        "review_tags": list(metadata["review_tags"]),
        "field_review_checklist": list(metadata["field_review_checklist"]),
    }


def _unique_sample_id(base_id: str, used_ids: set[str]) -> str:
    candidate = base_id
    suffix = 2
    while candidate in used_ids:
        candidate = f"{base_id}-{suffix}"
        suffix += 1
    used_ids.add(candidate)
    return candidate


def _field_feedback_placeholder_samples(used_ids: set[str]) -> list[dict]:
    placeholders = [
        {
            "sample_id": _unique_sample_id("field-feedback-trap-reflection-fn", used_ids),
            "alarm_type": "trap",
            "source": "manual/field-feedback/trap-reflection-closed-door.mp4",
            "evidence_sources": [],
            "expected": True,
            "predicted": False,
            "needs_review": True,
            "notes": "补入闭门有人但被反光光流误判为运行的漏报视频或连续截图。",
        },
        {
            "sample_id": _unique_sample_id("field-feedback-door-block-multi-exit-fp", used_ids),
            "alarm_type": "door_block",
            "source": "manual/field-feedback/door-block-multi-person-exit.mp4",
            "evidence_sources": [],
            "expected": False,
            "predicted": True,
            "needs_review": True,
            "notes": "补入多人正常出梯、门区方差高且画面延迟导致挡门误报的视频或截图。",
        },
    ]
    for sample in placeholders:
        sample.update(_field_review_metadata(sample["alarm_type"]))
    return placeholders


def _load_json(value, fallback):
    if value is None or value == "":
        return fallback
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


def _resolve_artifact_path(path_value: str, workspace_root: Path) -> Path:
    path = Path(str(path_value))
    if path.is_absolute():
        return path
    return workspace_root / path


def _copy_artifact(source: Path, destination_dir: Path, preferred_name: str) -> str | None:
    if not source.exists() or not source.is_file():
        return None

    destination_dir.mkdir(parents=True, exist_ok=True)
    suffix = source.suffix or ".jpg"
    destination = destination_dir / f"{preferred_name}{suffix}"
    shutil.copy2(source, destination)
    return destination.name


def _iter_alarm_rows(db_path: Path, alarm_types: Iterable[str], limit: int) -> list[sqlite3.Row]:
    placeholders = ",".join("?" for _ in alarm_types)
    sql = f"""
        SELECT *
        FROM alarms
        WHERE alarm_type IN ({placeholders})
        ORDER BY occurred_at DESC
        LIMIT ?
    """
    params = [*alarm_types, limit]
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return list(conn.execute(sql, params).fetchall())
    finally:
        conn.close()


def _build_sample(row: sqlite3.Row, output_dir: Path, workspace_root: Path) -> tuple[dict, list[str]]:
    alarm_id = row["id"]
    sample_dir = Path("evidence") / alarm_id
    absolute_sample_dir = output_dir / sample_dir
    warnings = []

    extra_data = _load_json(row["extra_data"], {})
    image_paths = _load_json(row["images"], [])
    evidence_frames = extra_data.get("evidence_frames") or []
    source_candidates = []
    if image_paths:
        source_candidates.append(image_paths[0])
    source_candidates.extend(item.get("path") for item in evidence_frames if isinstance(item, dict))

    copied_sources = []
    for index, source_value in enumerate(source_candidates):
        if not source_value:
            continue
        source_path = _resolve_artifact_path(source_value, workspace_root)
        copied_name = _copy_artifact(
            source=source_path,
            destination_dir=absolute_sample_dir,
            preferred_name="primary" if index == 0 else f"evidence_{index:02d}",
        )
        if copied_name:
            copied_sources.append(str(sample_dir / copied_name).replace("\\", "/"))
        else:
            warnings.append(f"{alarm_id}: evidence file missing: {source_value}")

    if not copied_sources:
        warnings.append(f"{alarm_id}: no evidence files available")

    source = copied_sources[0] if copied_sources else ""
    sample = {
        "sample_id": alarm_id,
        "alarm_type": row["alarm_type"],
        "source": source,
        "evidence_sources": copied_sources,
        "expected": None,
        "predicted": True,
        "needs_review": True,
        "alarm": {
            "id": alarm_id,
            "elevator_id": row["elevator_id"],
            "elevator_name": row["elevator_name"],
            "status": row["status"],
            "description": row["description"],
            "location": row["location"],
            "occurred_at": row["occurred_at"],
        },
        "detection_snapshot": extra_data.get("detection_snapshot"),
        "notes": "Review evidence and set expected to true or false before summarizing.",
    }
    sample.update(_field_review_metadata(row["alarm_type"]))
    return sample, warnings


def build_manifest_from_alarms(
    *,
    db_path: str | Path,
    output_dir: str | Path,
    workspace_root: str | Path = ".",
    site_name: str = "",
    limit: int = 100,
    alarm_types: Iterable[str] = DEFAULT_ALARM_TYPES,
    include_field_feedback_placeholders: bool = False,
) -> dict:
    db_path = Path(db_path)
    output_dir = Path(output_dir)
    workspace_root = Path(workspace_root)
    selected_alarm_types = tuple(alarm_types)
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = _iter_alarm_rows(db_path, selected_alarm_types, limit)
    samples = []
    warnings = []
    for row in rows:
        sample, sample_warnings = _build_sample(row, output_dir, workspace_root)
        samples.append(sample)
        warnings.extend(sample_warnings)

    if include_field_feedback_placeholders:
        used_ids = {str(sample.get("sample_id") or "") for sample in samples}
        samples.extend(_field_feedback_placeholder_samples(used_ids))

    manifest = {
        "site_name": site_name or output_dir.name,
        "generated_at": datetime.now().isoformat(),
        "source_db": str(db_path),
        "needs_review": True,
        "samples": samples,
        "manifest_warnings": warnings,
    }
    manifest_path = output_dir / "manifest.draft.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build a draft validation manifest from alarm evidence.")
    parser.add_argument("--db-path", default="data/elevator.db", help="SQLite elevator database path")
    parser.add_argument("--output-dir", required=True, help="directory for manifest.draft.json and copied evidence")
    parser.add_argument("--workspace-root", default=".", help="root used to resolve relative alarm image paths")
    parser.add_argument("--site-name", default="", help="site name written into the manifest")
    parser.add_argument("--limit", type=int, default=100, help="maximum alarm rows to include")
    parser.add_argument(
        "--include-field-feedback-placeholders",
        action="store_true",
        help="append manual placeholder samples for reflection trap misses and multi-person door-block false positives",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    manifest = build_manifest_from_alarms(
        db_path=args.db_path,
        output_dir=args.output_dir,
        workspace_root=args.workspace_root,
        site_name=args.site_name,
        limit=args.limit,
        include_field_feedback_placeholders=args.include_field_feedback_placeholders,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
