#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
from pathlib import Path

KNOWN_ALARM_TYPES = {"door_block", "trap", "offline", "temperature", "speed", "other"}
KNOWN_REVIEW_STATUSES = {"pending", "confirmed", "excluded"}


def _empty_stats() -> dict:
    return {
        "total_samples": 0,
        "true_positives": 0,
        "true_negatives": 0,
        "false_positives": 0,
        "false_negatives": 0,
    }


def _update_stats(stats: dict, expected: bool, predicted: bool) -> None:
    stats["total_samples"] += 1
    if expected and predicted:
        stats["true_positives"] += 1
    elif (not expected) and (not predicted):
        stats["true_negatives"] += 1
    elif (not expected) and predicted:
        stats["false_positives"] += 1
    else:
        stats["false_negatives"] += 1


def _attach_rates(stats: dict) -> dict:
    positives = stats["true_positives"] + stats["false_negatives"]
    negatives = stats["true_negatives"] + stats["false_positives"]
    predicted_positives = stats["true_positives"] + stats["false_positives"]
    correct = stats["true_positives"] + stats["true_negatives"]

    stats["positive_sample_count"] = positives
    stats["negative_sample_count"] = negatives
    stats["recall"] = round(stats["true_positives"] / positives, 4) if positives else None
    stats["precision"] = (
        round(stats["true_positives"] / predicted_positives, 4)
        if predicted_positives
        else None
    )
    stats["accuracy"] = round(correct / stats["total_samples"], 4) if stats["total_samples"] else None
    stats["false_positive_rate"] = round(stats["false_positives"] / negatives, 4) if negatives else None
    stats["false_negative_rate"] = round(stats["false_negatives"] / positives, 4) if positives else None
    stats["sample_warning"] = _build_sample_warning(stats)
    return stats


def _build_sample_warning(stats: dict) -> str | None:
    total = stats["total_samples"]
    positives = stats.get("positive_sample_count", 0)
    negatives = stats.get("negative_sample_count", 0)

    warnings = []
    if total < 30:
        warnings.append("total sample count is below 30")
    if positives < 5:
        warnings.append("positive sample count is below 5")
    if negatives < 5:
        warnings.append("negative sample count is below 5")

    if not warnings:
        return None
    return "; ".join(warnings) + "; do not treat these rates as field recognition claims"


def _sample_label(sample: dict, index: int) -> str:
    sample_id = str(sample.get("sample_id") or "").strip()
    return sample_id or f"sample[{index}]"


def _validate_sample(sample: dict, index: int, manifest_root: Path | None = None) -> list[str]:
    label = _sample_label(sample, index)
    warnings = []

    alarm_type = str(sample.get("alarm_type") or "").strip()
    if not alarm_type:
        warnings.append(f"{label}: missing alarm_type")
    elif alarm_type not in KNOWN_ALARM_TYPES:
        warnings.append(f"{label}: unknown alarm_type '{alarm_type}'")

    if not str(sample.get("sample_id") or "").strip():
        warnings.append(f"{label}: missing sample_id")
    if "expected" not in sample:
        warnings.append(f"{label}: missing expected")
    if "predicted" not in sample:
        warnings.append(f"{label}: missing predicted")

    source = str(sample.get("source") or "").strip()
    if not source:
        warnings.append(f"{label}: missing source")
    elif manifest_root is not None:
        source_path = Path(source)
        if not source_path.is_absolute():
            source_path = manifest_root / source_path
        if not source_path.exists():
            warnings.append(f"{label}: source file does not exist: {source}")

    return warnings


def _skip_reason(sample: dict) -> str | None:
    if sample.get("needs_review") is True:
        return "needs_review"
    review_status = _review_status(sample)
    if review_status == "pending":
        return "review_pending"
    if review_status == "excluded":
        return "review_excluded"
    if not isinstance(sample.get("expected"), bool):
        return "expected_not_boolean"
    if not isinstance(sample.get("predicted"), bool):
        return "predicted_not_boolean"
    return None


def _review_status(sample: dict) -> str:
    if "review_status" not in sample:
        return "confirmed"
    status = str(sample.get("review_status") or "").strip()
    if status in KNOWN_REVIEW_STATUSES:
        return status
    return "pending"


def summarize_manifest(manifest: dict, manifest_path: str | Path | None = None) -> dict:
    samples = manifest.get("samples", [])
    overall = _empty_stats()
    by_alarm_type: dict[str, dict] = {}
    manifest_root = Path(manifest_path).parent if manifest_path else None
    manifest_warnings: list[str] = []
    skipped_samples: list[dict] = []
    review_counts = {"confirmed": 0, "pending": 0, "excluded": 0}

    for index, sample in enumerate(samples):
        review_counts[_review_status(sample)] += 1
        manifest_warnings.extend(_validate_sample(sample, index, manifest_root))
        skip_reason = _skip_reason(sample)
        if skip_reason:
            skipped_samples.append(
                {
                    "sample_id": str(sample.get("sample_id") or f"sample[{index}]"),
                    "reason": skip_reason,
                }
            )
            continue

        alarm_type = sample.get("alarm_type", "unknown")
        expected = sample.get("expected")
        predicted = sample.get("predicted")

        _update_stats(overall, expected, predicted)
        stats = by_alarm_type.setdefault(alarm_type, _empty_stats())
        _update_stats(stats, expected, predicted)

    return {
        "overall": _attach_rates(overall),
        "by_alarm_type": {key: _attach_rates(value) for key, value in by_alarm_type.items()},
        "review_counts": review_counts,
        "manifest_warnings": manifest_warnings,
        "skipped_samples": skipped_samples,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Summarize labeled alarm-validation samples.")
    parser.add_argument("manifest", help="path to the labeled validation manifest json")
    parser.add_argument("--output", default="", help="optional output json path")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    summary = summarize_manifest(payload, manifest_path=manifest_path)

    summary_text = json.dumps(summary, ensure_ascii=False, indent=2)
    print(summary_text)

    if args.output:
        output_path = Path(args.output)
        if not output_path.is_absolute():
            output_path = manifest_path.parent / output_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(summary_text, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
