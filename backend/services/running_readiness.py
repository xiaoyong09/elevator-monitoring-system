"""Describe actual pure-video running evidence; do not claim an OCR backend."""
from __future__ import annotations


def running_readiness(elevator, diagnostics=None):
    rois = getattr(elevator, 'rois', []) or []
    floor = [r for r in rois if getattr(r, 'type', '') == 'floor_display']
    motion = [r for r in rois if getattr(r, 'type', '') == 'motion']
    running = (diagnostics or {}).get('running_evidence') or {}
    quality = running.get('floor_quality') or {}
    blockers = []
    if not floor:
        blockers.append('floor_roi_missing')
    if quality.get('assessment') in {'too_small', 'unusable', 'low_detail', 'invalid'}:
        blockers.append('floor_image_quality_insufficient')
    return dict(
        status='unavailable' if blockers else 'requires_field_validation',
        floor_roi_configured=bool(floor), motion_roi_count=len(motion),
        frame_change_backend='pixel_change_not_digit_ocr', digit_ocr_implemented=False,
        rust_engine_required=False, running_negative_test_passed=False,
        blockers=blockers, floor_quality=quality,
        guidance='楼层画面变化不等于识别楼层数字；需清晰原图和真实运行负例。'
                 '先用同码流高清画面重新标定，另取主码流须独立标定并验证时序与资源。'
                 '轿厢固定结构光流仅作辅助，无运行证据不表示电梯停止。')
