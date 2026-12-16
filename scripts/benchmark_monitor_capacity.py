"""Offline monitor load tests. No RTSP, notifications or database."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import sys
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector, configure_monitor_threads
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.roi_manager import ROI
from backend.core.onnx_runtime_backend import RUNTIME_PROVIDERS


def warmup(detectors):
    started = time.perf_counter()
    first = detectors[0]
    first.warmup_pool()
    status = first.get_status()
    if status['runtime_fallback']:
        raise RuntimeError(status['runtime_fallback'])
    return round(time.perf_counter() - started, 3)


def peak_mib():
    if sys.platform == 'win32':
        import ctypes
        class Counters(ctypes.Structure):
            _fields_ = [('size', ctypes.c_uint32), ('faults', ctypes.c_uint32),
                        ('peak', ctypes.c_size_t), ('rest', ctypes.c_size_t * 7)]
        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        handle = ctypes.c_void_p(-1)
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle,
                                                   ctypes.byref(counters), counters.size):
            return round(counters.peak / 2**20, 1)
        raise ctypes.WinError()
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == 'darwin' else 1024), 1)


def setup(slots):
    os.environ['ELEVATOR_AI_POOL_SIZE'] = str(slots)
    os.environ.pop('ELEVATOR_MONITOR_RUNTIME_ROOT', None)
    if not configure_monitor_threads():
        cv2.setNumThreads(1)  # Keep thread count identical in the control run.


def run_video(channels, slots, seconds, video, roi_config, dynamic=False):
    """Pace each independent decoder at source FPS without dropping late frames."""
    if not video.is_file() or not roi_config.is_file():
        raise ValueError('Local video and ROI JSON required')
    setup(slots)
    scene = json.loads(roi_config.read_text(encoding='utf-8-sig'))
    streams = []
    try:
        for index in range(channels):
            monitor = ElevatorMonitor(ElevatorConfig(
                elevator_id=f'capacity-{index}', ai_vision_enabled=True, ai_vision_input_size=640,
                ai_vision_model_path=str(ROOT/'assets/models/yolov8n.onnx')))
            cap = cv2.VideoCapture(str(video))
            streams.append((monitor, cap))
            for i, region in enumerate(scene['rois']):
                monitor.roi_manager.add_roi(ROI.from_dict(dict({'id': str(i), 'name': region['type']}, **region)))
            if not cap.isOpened() or not monitor.roi_manager.get_door_roi() or not monitor.roi_manager.get_detection_roi():
                raise ValueError('Video must decode and have door and detection ROIs')
        fps = streams[0][1].get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError('Invalid FPS')
        frames = math.ceil(seconds * fps)

        def process(index):
            monitor, cap = streams[index]
            monitor._is_running = True
            detector = monitor.ai_vision_detector
            delays, results = [], {}
            analyzed = 0
            for n in range(frames):
                due = start + n / fps
                time.sleep(max(0., due - time.perf_counter()))
                ok, frame = cap.read()
                if not ok:
                    raise ValueError('Video ended before requested duration')
                monitor.roi_manager.set_frame_shape(*frame.shape[:2])
                monitor._handle_frame_success(frame)
                if n >= fps:
                    monitor._stats['fps'] = round(fps)
                state = monitor.state_machine.get_status()['state']
                magnitude = monitor._latest_stats.get('motion', {}).get('flow_mag', 0.)
                if not dynamic or monitor._should_process(time.time(), monitor._get_target_fps(state, magnitude)):
                    monitor._process_frame(frame)
                    analyzed += 1
                delays.append((time.perf_counter() - due) * 1000)
                result = detector.get_latest_result()
                if result['status'] == 'inference_error':
                    raise RuntimeError(result['reason'])
                if result['status'] == 'inferred':
                    results[result['submitted_at']] = result['updated_at']
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                status = detector.get_status()
                if status['completed_jobs'] + status['expired_pool_jobs'] + status['replaced_pending_jobs'] >= status['submitted_jobs']:
                    break
                time.sleep(.02)
            status = detector.get_status()
            return dict(observed=len(results), analyzed=analyzed, expired=status['expired_pool_jobs'],
                        submitted=status['submitted_jobs'], completed=status['completed_jobs'],
                        actual=status['runtime_active'], fallback=status['runtime_fallback'],
                        replaced=status['replaced_pending_jobs'],
                        max_ai_ms=round(max(((t-s)*1000 for s, t in results.items()), default=0), 1),
                        p95_frame_ms=round(sorted(delays)[math.ceil(.95 * frames)-1], 1),
                        last_frame_ms=round(delays[-1], 1), max_frame_ms=round(max(delays), 1),
                        over_frame_budget=sum(d > 1000 / fps for d in delays),
                        event_buffer_frames=len(monitor._event_frame_history))

        warmup_s = warmup([m.ai_vision_detector for m, _ in streams])
        cpu = time.process_time()
        start = time.perf_counter() + .25
        with ThreadPoolExecutor(max_workers=channels) as workers:
            rows = list(workers.map(process, range(channels)))
        return dict(scope='synchronized_local_decode_no_ui_or_delivery',
                    warmup_s=warmup_s, runtime=os.environ.get('ELEVATOR_AI_RUNTIME', 'opencv'),
                    sampling='dynamic' if dynamic else 'every_frame',
                    channels=channels, slots=slots, seconds=seconds, frames_per_channel=frames,
                    fps=fps, opencv_threads=cv2.getNumThreads(), peak_mib=peak_mib(),
                    elapsed_s=round(time.perf_counter()-start, 2), cpu_s=round(time.process_time()-cpu, 2),
                    per_channel=rows)
    finally:
        for monitor, cap in streams:
            monitor.stop()
            cap.release()


def run(channels, slots, rounds):
    setup(slots)
    image = cv2.imdecode(np.fromfile(ROOT/'data/validation/video-only/bus.jpg', np.uint8), cv2.IMREAD_COLOR)
    frame = cv2.resize(image, (352, 288))
    roi = ROI(id='full', name='full', type='detection', x=0, y=0, width=352, height=288)
    detectors = [AIVisionDetector(AIVisionConfig(enabled=True, model_path=str(ROOT/'assets/models/yolov8n.onnx'),
                                                 input_size=640)) for _ in range(channels)]
    latencies, counts, predictions = [], [0]*channels, set()
    previous = [None]*channels
    sent = 0
    warmup_s = warmup(detectors)
    start = time.monotonic()
    cpu = time.process_time()
    try:
        while True:
            elapsed = time.monotonic() - start
            if sent < channels * rounds and elapsed >= sent / channels:
                detectors[sent % channels].update(frame, roi, force=True)
                sent += 1
            for index, detector in enumerate(detectors):
                result = detector.get_latest_result()
                if result['status'] == 'inference_error':
                    raise RuntimeError(result['reason'])
                if result['status'] == 'inferred' and result['submitted_at'] != previous[index]:
                    previous[index] = result['submitted_at']
                    counts[index] += 1
                    latencies.append((result['updated_at'] - result['submitted_at'])*1000)
                    predictions.add(json.dumps([(d['class_id'], d['box'], d['confidence'])
                                                for d in result['detections']], sort_keys=True))
            if len(latencies) == channels * rounds or elapsed > rounds + 4:
                break
            time.sleep(.005)
        return dict(scope='staggered_person_dual_view_only', channels=channels, slots=slots, rounds=rounds,
                    warmup_s=warmup_s, actual=sorted({d.get_status()['runtime_active'] for d in detectors}),
                    fallback=sorted({d.get_status()['runtime_fallback'] for d in detectors}),
                    opencv_threads=cv2.getNumThreads(), submitted=sent, observed=len(latencies),
                    per_channel=counts, output_variants=len(predictions), peak_mib=peak_mib(),
                    p95_ms=round(sorted(latencies)[math.ceil(.95*len(latencies))-1], 1) if latencies else None,
                    max_ms=round(max(latencies), 1) if latencies else None,
                    expired=sum(d.get_status()['expired_pool_jobs'] for d in detectors),
                    replaced=sum(d.get_status()['replaced_pending_jobs'] for d in detectors),
                    elapsed_s=round(elapsed, 2), cpu_s=round(time.process_time()-cpu, 2))
    finally:
        for detector in detectors:
            detector.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channels', type=int, choices=(9, 16), required=True)
    parser.add_argument('--slots', type=int, choices=range(17), required=True)
    parser.add_argument('--rounds', type=int, default=6)
    parser.add_argument('--video', type=Path, help='Local video mode uses rounds as seconds')
    parser.add_argument('--roi-config', type=Path)
    parser.add_argument('--dynamic', action='store_true', help='Use monitor FPS gates with local video')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--runtime', choices=['opencv', *RUNTIME_PROVIDERS], default='opencv')
    args = parser.parse_args()
    if args.runtime != 'opencv' and not args.slots:
        parser.error('Accelerated engines require --slots >= 1')
    os.environ['ELEVATOR_AI_RUNTIME'] = args.runtime
    if not 1 <= args.rounds <= 600:
        parser.error('rounds must be in 1..600')
    if bool(args.video) != bool(args.roi_config):
        parser.error('Provide both --video and --roi-config')
    if args.dynamic and not args.video:
        parser.error('--dynamic needs --video')
    data = (run_video(args.channels, args.slots, args.rounds, args.video, args.roi_config, args.dynamic)
            if args.video else run(args.channels, args.slots, args.rounds))
    report = json.dumps(data, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(report)
    print(report)
