"""Read-only RTSP stream quality check. The URL and credentials are never saved."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import statistics
import time

import cv2
import numpy as np


def _summary(values):
    if not values:
        return {'count': 0, 'p50': None, 'p95': None, 'max': None}
    ordered = sorted(float(value) for value in values)
    return {'count': len(ordered), 'p50': round(statistics.median(ordered), 3),
            'p95': round(ordered[min(len(ordered)-1, math.ceil(.95*len(ordered))-1)], 3),
            'max': round(max(ordered), 3)}


def inspect_stream(url, *, profile='unknown', samples=90, timeout_ms=5000):
    if not str(url).lower().startswith(('rtsp://', 'rtsps://')):
        raise ValueError('只接受RTSP/RTSPS流地址')
    if not 10 <= samples <= 1000:
        raise ValueError('samples必须在10到1000之间')
    if not 1000 <= timeout_ms <= 30000:
        raise ValueError('timeout_ms必须在1000到30000之间')

    os.environ.setdefault('OPENCV_FFMPEG_CAPTURE_OPTIONS',
        f'rtsp_transport;tcp|stimeout;{timeout_ms * 1000}')
    try:
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, timeout_ms,
             cv2.CAP_PROP_READ_TIMEOUT_MSEC, timeout_ms])
    except (TypeError, cv2.error):
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError('无法打开流。检查授权、网络、RTSP地址和OpenCV FFmpeg支持。')

    resolutions = Counter()
    gaps, luma, blur, exact_repeats = [], [], [], 0
    previous_time = None
    previous_thumb = None
    first_read_ms = None
    frames = 0
    start = time.perf_counter()
    try:
        for _ in range(samples):
            ok, frame = cap.read()
            after = time.perf_counter()
            if first_read_ms is None:
                first_read_ms = (after - start) * 1000
            if not ok or frame is None:
                break
            frames += 1
            height, width = frame.shape[:2]
            resolutions[f'{width}x{height}'] += 1
            if previous_time is not None:
                gaps.append((after - previous_time) * 1000)
            previous_time = after
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            luma.append(float(gray.mean()))
            blur.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
            thumb = cv2.resize(gray, (32, 18), interpolation=cv2.INTER_AREA)
            if previous_thumb is not None and np.array_equal(thumb, previous_thumb):
                exact_repeats += 1
            previous_thumb = thumb
    finally:
        cap.release()

    elapsed = time.perf_counter() - start
    dominant_resolution = resolutions.most_common(1)[0][0] if resolutions else None
    width, height = (map(int, dominant_resolution.split('x')) if dominant_resolution else (0, 0))
    if width < 640 or height < 360:
        gate = 'source_resolution_insufficient'
    elif width * height > 1920 * 1080:
        gate = 'source_resolution_exceeds_budget'
    elif len(resolutions) > 1:
        gate = 'unstable_resolution'
    elif frames < samples:
        gate = 'stream_ended_before_sample_target'
    else:
        gate = 'resolution_supported_for_experiment'
    return {
        'source_kind': 'rtsp',
        'profile_declared_by_operator': profile,
        'url_or_credentials_saved': False,
        'requested_samples': samples,
        'decoded_samples': frames,
        'resolution_counts': dict(resolutions),
        'input_gate': gate,
        'first_frame_ms': round(first_read_ms, 2) if first_read_ms is not None else None,
        'read_gap_ms': _summary(gaps),
        'sampled_frames_per_second': round((frames - 1) / elapsed, 3) if frames > 1 and elapsed > 0 else None,
        'mean_luma_0_255': round(statistics.mean(luma), 2) if luma else None,
        'mean_laplacian_variance': round(statistics.mean(blur), 2) if blur else None,
        'identical_thumbnail_pairs': exact_repeats,
        'elapsed_seconds': round(elapsed, 3),
        'source_frame_age': 'not_measured_requires_synchronized_camera_osd_or_rtp_pts',
        'note': 'A supported resolution is only an input condition. It does not verify that this is the camera main stream or prove recognition accuracy.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url-env', default='ELEVATOR_RTSP_URL',
        help='RTSP地址所在环境变量名，避免把账号口令写入命令行')
    parser.add_argument('--profile', choices=('main', 'sub', 'unknown'), default='unknown',
        help='由操作人员根据摄像机配置页选择，工具不会自行推断主/子码流')
    parser.add_argument('--samples', type=int, default=90)
    parser.add_argument('--timeout-ms', type=int, default=5000)
    parser.add_argument('--output', required=True, help='新建JSON报告路径，已存在文件不覆盖')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        parser.error(f'报告文件已存在，不覆盖：{output}')
    url = os.environ.get(args.url_env, '').strip()
    if not url:
        parser.error(f'环境变量{args.url_env}未设置')
    try:
        result = inspect_stream(url, profile=args.profile, samples=args.samples, timeout_ms=args.timeout_ms)
    except (ValueError, RuntimeError) as error:
        parser.error(str(error))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
