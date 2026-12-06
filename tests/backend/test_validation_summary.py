from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from scripts.validation_summary import summarize_manifest  # noqa: E402


def test_summarize_manifest_counts_false_positives_and_negatives():
    manifest = {
        "samples": [
            {"alarm_type": "door_block", "expected": True, "predicted": True},
            {"alarm_type": "door_block", "expected": True, "predicted": False},
            {"alarm_type": "door_block", "expected": False, "predicted": True},
            {"alarm_type": "trap", "expected": False, "predicted": False},
            {"alarm_type": "trap", "expected": True, "predicted": False},
        ]
    }

    summary = summarize_manifest(manifest)

    assert summary["overall"]["total_samples"] == 5
    assert summary["overall"]["false_positives"] == 1
    assert summary["overall"]["false_negatives"] == 2
    assert summary["overall"]["positive_sample_count"] == 3
    assert summary["overall"]["negative_sample_count"] == 2
    assert summary["overall"]["precision"] == 0.5
    assert summary["overall"]["accuracy"] == 0.4
    assert summary["overall"]["false_negative_rate"] == 0.6667
    assert summary["overall"]["sample_warning"] is not None
    assert summary["by_alarm_type"]["door_block"]["false_negatives"] == 1
    assert summary["by_alarm_type"]["door_block"]["false_positives"] == 1
    assert summary["by_alarm_type"]["door_block"]["precision"] == 0.5
    assert summary["by_alarm_type"]["door_block"]["accuracy"] == 0.3333
    assert summary["by_alarm_type"]["trap"]["false_negatives"] == 1
    assert summary["by_alarm_type"]["trap"]["false_negative_rate"] == 1.0


def test_summarize_manifest_reports_manifest_quality_warnings(tmp_path):
    videos_dir = tmp_path / "videos"
    videos_dir.mkdir()
    (videos_dir / "present.mp4").write_bytes(b"demo")
    manifest_path = tmp_path / "manifest.json"
    manifest = {
        "samples": [
            {
                "sample_id": "missing-source",
                "alarm_type": "door_block",
                "source": "videos/missing.mp4",
                "expected": True,
            },
            {
                "sample_id": "",
                "alarm_type": "bad-type",
                "source": "videos/present.mp4",
                "predicted": False,
            },
        ]
    }

    summary = summarize_manifest(manifest, manifest_path=manifest_path)

    warnings = summary["manifest_warnings"]
    assert any("missing-source" in item and "source file does not exist" in item for item in warnings)
    assert any("missing predicted" in item for item in warnings)
    assert any("sample[1]" in item and "missing expected" in item for item in warnings)
    assert any("sample[1]" in item and "missing sample_id" in item for item in warnings)
    assert any("bad-type" in item and "unknown alarm_type" in item for item in warnings)


def test_summarize_manifest_skips_review_pending_samples():
    manifest = {
        "samples": [
            {"sample_id": "labeled", "alarm_type": "trap", "expected": True, "predicted": True},
            {
                "sample_id": "draft",
                "alarm_type": "door_block",
                "expected": None,
                "predicted": True,
                "needs_review": True,
            },
        ]
    }

    summary = summarize_manifest(manifest)

    assert summary["overall"]["total_samples"] == 1
    assert summary["overall"]["true_positives"] == 1
    assert summary["skipped_samples"] == [
        {"sample_id": "draft", "reason": "needs_review"}
    ]


def test_summarize_manifest_uses_only_confirmed_review_samples():
    manifest = {
        "samples": [
            {
                "sample_id": "confirmed",
                "alarm_type": "trap",
                "expected": True,
                "predicted": True,
                "review_status": "confirmed",
            },
            {
                "sample_id": "pending",
                "alarm_type": "trap",
                "expected": True,
                "predicted": True,
                "review_status": "pending",
            },
            {
                "sample_id": "excluded",
                "alarm_type": "door_block",
                "expected": False,
                "predicted": True,
                "review_status": "excluded",
            },
        ]
    }

    summary = summarize_manifest(manifest)

    assert summary["overall"]["total_samples"] == 1
    assert summary["overall"]["true_positives"] == 1
    assert summary["review_counts"] == {
        "confirmed": 1,
        "pending": 1,
        "excluded": 1,
    }
    assert summary["skipped_samples"] == [
        {"sample_id": "pending", "reason": "review_pending"},
        {"sample_id": "excluded", "reason": "review_excluded"},
    ]
