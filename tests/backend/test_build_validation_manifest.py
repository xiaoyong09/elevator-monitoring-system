import json
import sqlite3
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from scripts.build_validation_manifest import build_manifest_from_alarms  # noqa: E402


def _create_alarm_db(db_path: Path, workspace_root: Path):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE alarms (
                id TEXT PRIMARY KEY,
                elevator_id TEXT,
                elevator_name TEXT,
                alarm_type TEXT,
                status TEXT,
                description TEXT,
                location TEXT,
                extra_data TEXT,
                images TEXT,
                occurred_at TEXT
            )
            """
        )
        primary = workspace_root / "logs" / "alarms" / "primary.jpg"
        evidence = workspace_root / "logs" / "alarms" / "evidence.jpg"
        primary.parent.mkdir(parents=True)
        primary.write_bytes(b"primary")
        evidence.write_bytes(b"evidence")
        conn.execute(
            """
            INSERT INTO alarms
            (id, elevator_id, elevator_name, alarm_type, status, description, location, extra_data, images, occurred_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "alarm-1",
                "elevator-1",
                "A座1号梯",
                "trap",
                "pending",
                "疑似困人",
                "A座",
                json.dumps(
                    {
                        "detection_snapshot": {"stats": {"people": {"confidence": 0.88}}},
                        "evidence_frames": [{"path": "logs/alarms/evidence.jpg"}],
                    },
                    ensure_ascii=False,
                ),
                json.dumps(["logs/alarms/primary.jpg"], ensure_ascii=False),
                "2026-05-01T10:00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()


def test_build_manifest_from_alarm_evidence_copies_files_and_marks_review_pending(tmp_path):
    db_path = tmp_path / "elevator.db"
    workspace_root = tmp_path / "workspace"
    output_dir = tmp_path / "validation" / "site-a"
    workspace_root.mkdir()
    _create_alarm_db(db_path, workspace_root)

    manifest = build_manifest_from_alarms(
        db_path=db_path,
        output_dir=output_dir,
        workspace_root=workspace_root,
        site_name="site-a",
    )

    manifest_path = output_dir / "manifest.draft.json"
    assert manifest_path.exists()
    assert manifest["site_name"] == "site-a"
    assert len(manifest["samples"]) == 1

    sample = manifest["samples"][0]
    assert sample["sample_id"] == "alarm-1"
    assert sample["alarm_type"] == "trap"
    assert sample["predicted"] is True
    assert sample["expected"] is None
    assert sample["needs_review"] is True
    assert sample["source"].endswith("alarm-1/primary.jpg")
    assert len(sample["evidence_sources"]) == 2
    assert (output_dir / sample["source"]).exists()
    assert all((output_dir / item).exists() for item in sample["evidence_sources"])
    assert sample["detection_snapshot"]["stats"]["people"]["confidence"] == 0.88
    assert "field_feedback:trap_false_negative" in sample["review_tags"]
    assert any("反光" in item for item in sample["field_review_checklist"])


def test_build_manifest_warns_when_alarm_has_no_evidence_files(tmp_path):
    db_path = tmp_path / "elevator.db"
    workspace_root = tmp_path / "workspace"
    output_dir = tmp_path / "validation" / "site-a"
    workspace_root.mkdir()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE alarms (
                id TEXT PRIMARY KEY,
                elevator_id TEXT,
                elevator_name TEXT,
                alarm_type TEXT,
                status TEXT,
                description TEXT,
                location TEXT,
                extra_data TEXT,
                images TEXT,
                occurred_at TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO alarms
            (id, elevator_id, elevator_name, alarm_type, status, description, location, extra_data, images, occurred_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "alarm-no-evidence",
                "elevator-1",
                "A座1号梯",
                "door_block",
                "pending",
                "挡门",
                "A座",
                "{}",
                "[]",
                "2026-05-01T10:00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    manifest = build_manifest_from_alarms(
        db_path=db_path,
        output_dir=output_dir,
        workspace_root=workspace_root,
        site_name="site-a",
    )

    assert manifest["samples"][0]["source"] == ""
    assert "field_feedback:door_block_false_positive" in manifest["samples"][0]["review_tags"]
    assert manifest["manifest_warnings"] == [
        "alarm-no-evidence: no evidence files available"
    ]


def test_build_manifest_can_append_field_feedback_placeholder_samples(tmp_path):
    db_path = tmp_path / "elevator.db"
    workspace_root = tmp_path / "workspace"
    output_dir = tmp_path / "validation" / "site-a"
    workspace_root.mkdir()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE alarms (
                id TEXT PRIMARY KEY,
                elevator_id TEXT,
                elevator_name TEXT,
                alarm_type TEXT,
                status TEXT,
                description TEXT,
                location TEXT,
                extra_data TEXT,
                images TEXT,
                occurred_at TEXT
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    manifest = build_manifest_from_alarms(
        db_path=db_path,
        output_dir=output_dir,
        workspace_root=workspace_root,
        site_name="site-a",
        include_field_feedback_placeholders=True,
    )

    samples_by_id = {sample["sample_id"]: sample for sample in manifest["samples"]}
    trap_sample = samples_by_id["field-feedback-trap-reflection-fn"]
    door_sample = samples_by_id["field-feedback-door-block-multi-exit-fp"]

    assert trap_sample["alarm_type"] == "trap"
    assert trap_sample["expected"] is True
    assert trap_sample["predicted"] is False
    assert "field_feedback:trap_false_negative" in trap_sample["review_tags"]
    assert any("flow_mag" in item for item in trap_sample["field_review_checklist"])

    assert door_sample["alarm_type"] == "door_block"
    assert door_sample["expected"] is False
    assert door_sample["predicted"] is True
    assert "field_feedback:door_block_false_positive" in door_sample["review_tags"]
    assert any("多人正常出梯" in item for item in door_sample["field_review_checklist"])
