"""
运动检测模块。
实现光流法与帧差法的融合检测，用于判断电梯是否处于运行状态。
"""

from collections import deque
from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np


@dataclass
class MotionConfig:
    """运动检测配置"""

    flow_pyr_scale: float = 0.5
    flow_levels: int = 3
    flow_window_size: int = 15
    flow_iterations: int = 3
    flow_poly_n: int = 5
    flow_poly_sigma: float = 1.2
    diff_threshold: int = 30
    diff_block_size: int = 8
    flow_threshold: float = 0.5
    diff_threshold_ratio: float = 0.1
    flow_weight: float = 0.6
    diff_weight: float = 0.4


class MotionDetector:
    """
    运动检测器。

    设计目标：
    - 光流为主，用来判断连续轻微振动
    - 帧差为辅，用来识别明显图像变化
    - 避免把纯光照变化误判为电梯运行
    """

    def __init__(self, config: Optional[MotionConfig] = None, mask: Optional[np.ndarray] = None):
        self.config = config or MotionConfig()
        self.mask = mask
        self._background: Optional[np.ndarray] = None
        self._prev_gray: Optional[np.ndarray] = None
        self._flow_history = deque(maxlen=30)
        self._diff_history = deque(maxlen=30)
        self._is_running = False

    def set_mask(self, mask: np.ndarray):
        """设置屏蔽掩码"""
        if mask is not None and mask.size > 0:
            self.mask = mask.astype(np.uint8)

    def detect_optical_flow(self, prev_frame: np.ndarray, curr_frame: np.ndarray) -> Tuple[float, float]:
        """计算平均光流幅度与方向"""
        if prev_frame is None or curr_frame is None:
            return 0.0, 0.0

        # 单通道直接复用，避免与 BGR 输入混用时产生冗余 cvtColor
        prev_gray = prev_frame if prev_frame.ndim == 2 else cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)
        curr_gray = curr_frame if curr_frame.ndim == 2 else cv2.cvtColor(curr_frame, cv2.COLOR_BGR2GRAY)

        flow = cv2.calcOpticalFlowFarneback(
            prev_gray,
            curr_gray,
            None,
            self.config.flow_pyr_scale,
            self.config.flow_levels,
            self.config.flow_window_size,
            self.config.flow_iterations,
            self.config.flow_poly_n,
            self.config.flow_poly_sigma,
            0,
        )

        magnitude, angle = cv2.cartToPolar(flow[..., 0], flow[..., 1])

        # 用 mask 过滤统计区域：在完整光流计算后再屏蔽，避免 0 像素边缘
        # 产生虚假光流，同时只统计 ROI 内的真实运动。
        if self.mask is not None:
            roi = self.mask > 0
            magnitude = magnitude[roi]
            angle = angle[roi]

        usable = magnitude < 100
        valid = magnitude[usable]
        if len(valid) == 0:
            return 0.0, 0.0

        avg_magnitude = float(np.mean(valid))
        avg_angle = float(np.mean(angle[usable]))
        return avg_magnitude, avg_angle

    def detect_frame_diff(self, background: np.ndarray, curr_frame: np.ndarray) -> float:
        """计算背景帧与当前帧之间的差异比例"""
        if background is None or curr_frame is None:
            return 0.0

        bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)
        curr_gray = curr_frame if curr_frame.ndim == 2 else cv2.cvtColor(curr_frame, cv2.COLOR_BGR2GRAY)

        diff = cv2.absdiff(bg_gray, curr_gray)
        _, diff_thresh = cv2.threshold(
            diff,
            self.config.diff_threshold,
            255,
            cv2.THRESH_BINARY,
        )

        # 用 mask 过滤统计区域：分母改为 mask 内有效像素数，避免 ROI 较小时
        # diff_ratio 被整帧面积稀释，从而更真实反映 ROI 内的变化比例。
        if self.mask is not None:
            roi = self.mask > 0
            masked_diff = diff_thresh[roi]
            return float(np.count_nonzero(masked_diff) / max(masked_diff.size, 1))

        return float(np.count_nonzero(diff_thresh) / diff_thresh.size)

    def detect(self, frame: np.ndarray) -> Tuple[bool, dict]:
        """综合判断是否检测到运行状态"""
        if frame is None:
            return False, {}

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self._prev_gray is None:
            self._prev_gray = gray
            self._background = frame.copy()
            return False, {"flow_mag": 0, "diff_ratio": 0, "confidence": 0}

        # prev_gray 已是单通道，直接传给光流计算，避免 BGR↔Gray 冗余转换
        flow_mag, flow_angle = self.detect_optical_flow(self._prev_gray, gray)
        diff_ratio = self.detect_frame_diff(self._background, gray)

        self._flow_history.append(flow_mag)
        self._diff_history.append(diff_ratio)

        flow_running = flow_mag > self.config.flow_threshold
        diff_running = diff_ratio > self.config.diff_threshold_ratio
        is_light_change = diff_running and flow_mag < self.config.flow_threshold * 0.5

        if is_light_change:
            is_running = False
        else:
            is_running = flow_running

        if not is_running:
            alpha = 0.01
            self._background = cv2.addWeighted(self._background, 1 - alpha, frame, alpha, 0)

        self._prev_gray = gray
        self._is_running = is_running

        if len(self._flow_history) >= 5:
            recent = list(self._flow_history)[-5:]
            flow_stability = 1.0 - (np.std(recent) / (np.mean(recent) + 0.1))
            confidence = max(0, min(1, flow_stability))
        else:
            confidence = 0.5

        stats = {
            "flow_mag": round(flow_mag, 4),
            "flow_angle": round(flow_angle, 2),
            "diff_ratio": round(diff_ratio, 4),
            "is_running": is_running,
            "is_light_change": is_light_change,
            "confidence": round(confidence, 2),
            "flow_threshold": self.config.flow_threshold,
            "history_avg_flow": round(np.mean(list(self._flow_history)), 4) if self._flow_history else 0,
        }
        return is_running, stats

    def update_background(self, frame: np.ndarray):
        """手动更新背景帧"""
        self._background = frame.copy()

    def reset(self):
        """重置检测器"""
        self._background = None
        self._prev_gray = None
        self._flow_history.clear()
        self._diff_history.clear()
        self._is_running = False

    def get_status(self) -> dict:
        """获取当前检测状态"""
        return {
            "is_running": self._is_running,
            "flow_history_size": len(self._flow_history),
            "avg_flow": round(np.mean(list(self._flow_history)), 4) if self._flow_history else 0,
            "avg_diff": round(np.mean(list(self._diff_history)), 4) if self._diff_history else 0,
            "config": {
                "flow_threshold": self.config.flow_threshold,
                "diff_threshold_ratio": self.config.diff_threshold_ratio,
            },
        }

    def calibrate(self, frames: list, duration_seconds: float = 10):
        """根据采样帧自动调整阈值"""
        if not frames or len(frames) < 10:
            return

        flow_values = []
        diff_values = []

        for index in range(1, len(frames)):
            prev = frames[index - 1]
            curr = frames[index]
            flow_mag, _ = self.detect_optical_flow(prev, curr)
            diff_ratio = self.detect_frame_diff(frames[0], curr)
            flow_values.append(flow_mag)
            diff_values.append(diff_ratio)

        if flow_values:
            avg_flow = float(np.mean(flow_values))
            p90_flow = float(np.percentile(flow_values, 90))
            self.config.flow_threshold = max(0.35, avg_flow * 1.1, p90_flow * 1.25)

        if diff_values:
            avg_diff = float(np.mean(diff_values))
            p90_diff = float(np.percentile(diff_values, 90))
            self.config.diff_threshold_ratio = min(
                0.75,
                max(0.08, avg_diff * 1.1, p90_diff * 1.25),
            )

    def get_stats(self) -> dict:
        """获取详细统计信息"""
        return {
            "flow_history": list(self._flow_history),
            "diff_history": list(self._diff_history),
            "is_calibrated": len(self._flow_history) >= 30,
        }
