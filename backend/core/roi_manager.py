"""
ROI管理模块
管理门缝ROI、广告屏屏蔽区域、有人检测区域
"""

import cv2
import numpy as np
from typing import List, Optional, Tuple
from dataclasses import dataclass, field
import json


@dataclass
class ROI:
    """ROI区域定义"""
    id: str
    name: str
    type: str  # 'door', 'mask', 'detection', 'floor_display'
    x: int
    y: int
    width: int
    height: int
    color: Tuple[int, int, int] = (0, 255, 0)
    enabled: bool = True

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'type': self.type,
            'x': self.x,
            'y': self.y,
            'width': self.width,
            'height': self.height,
            'color': list(self.color),
            'enabled': self.enabled
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'ROI':
        return cls(
            id=data['id'],
            name=data['name'],
            type=data['type'],
            x=data['x'],
            y=data['y'],
            width=data['width'],
            height=data['height'],
            color=tuple(data['color']) if 'color' in data else (0, 255, 0),
            enabled=data.get('enabled', True)
        )

    def contains(self, px: int, py: int) -> bool:
        """检查点是否在ROI内"""
        return (self.x <= px <= self.x + self.width and
                self.y <= py <= self.y + self.height)


class ROIManager:
    """
    ROI管理器

    功能：
    - 管理多个ROI区域
    - 生成屏蔽掩码
    - 可视化ROI绘制
    - ROI持久化存储
    """

    def __init__(self):
        self._rois: List[ROI] = []
        self._mask_cache: Optional[np.ndarray] = None
        self._mask_dirty = True
        self._frame_shape: Tuple[int, int, int] = (480, 640, 3)

    def set_frame_shape(self, height: int, width: int, channels: int = 3):
        """设置帧尺寸"""
        self._frame_shape = (height, width, channels)
        self._mask_dirty = True

    def add_roi(self, roi: ROI) -> bool:
        """添加ROI"""
        # 检查是否与现有ROI重叠（对于门缝ROI不允许重叠）
        if roi.type == 'door':
            for existing in self._rois:
                if existing.type == 'door':
                    return False

        self._rois.append(roi)
        self._mask_dirty = True
        return True

    def remove_roi(self, roi_id: str) -> bool:
        """移除ROI"""
        self._rois = [r for r in self._rois if r.id != roi_id]
        self._mask_dirty = True
        return True

    def update_roi(self, roi_id: str, **kwargs) -> bool:
        """更新ROI"""
        for roi in self._rois:
            if roi.id == roi_id:
                for key, value in kwargs.items():
                    if hasattr(roi, key):
                        setattr(roi, key, value)
                self._mask_dirty = True
                return True
        return False

    def get_roi(self, roi_id: str) -> Optional[ROI]:
        """获取ROI"""
        for roi in self._rois:
            if roi.id == roi_id:
                return roi
        return None

    def get_rois_by_type(self, roi_type: str) -> List[ROI]:
        """按类型获取ROI"""
        return [r for r in self._rois if r.type == roi_type and r.enabled]

    def get_door_roi(self) -> Optional[ROI]:
        """获取门缝ROI"""
        doors = self.get_rois_by_type('door')
        return doors[0] if doors else None

    def get_mask_rois(self) -> List[ROI]:
        """获取屏蔽ROI列表"""
        return self.get_rois_by_type('mask')

    def get_detection_roi(self) -> Optional[ROI]:
        """获取有人检测ROI"""
        detections = self.get_rois_by_type('detection')
        return detections[0] if detections else None

    def get_doorway_roi(self) -> Optional[ROI]:
        """Return the independently configured doorway threshold ROI."""
        doorways = self.get_rois_by_type('doorway')
        return doorways[0] if doorways else None

    def get_motion_rois(self) -> List[ROI]:
        """Return optional regions used to corroborate elevator movement."""
        return self.get_rois_by_type('motion')

    def generate_mask(self, frame_shape: Optional[Tuple[int, int]] = None) -> np.ndarray:
        """
        生成屏蔽掩码

        掩码为二值图，白色区域为需要检测的区域，黑色区域为屏蔽区域
        """
        h, w = frame_shape or (self._frame_shape[0], self._frame_shape[1])

        if not self._mask_dirty and self._mask_cache is not None:
            if self._mask_cache.shape[:2] == (h, w):
                return self._mask_cache.copy()

        # 创建全白掩码（1表示需要检测）
        mask = np.ones((h, w), dtype=np.uint8) * 255

        # 将所有mask类型ROI区域设为黑色（0表示屏蔽）
        for roi in self.get_mask_rois():
            x1 = max(0, roi.x)
            y1 = max(0, roi.y)
            x2 = min(w, roi.x + roi.width)
            y2 = min(h, roi.y + roi.height)
            if x2 > x1 and y2 > y1:
                mask[y1:y2, x1:x2] = 0

        self._mask_cache = mask
        self._mask_dirty = False
        return mask.copy()

    def generate_inverse_mask(self, frame_shape: Optional[Tuple[int, int]] = None) -> np.ndarray:
        """生成反向掩码（屏蔽区域为1，检测区域为0）"""
        mask = self.generate_mask(frame_shape)
        return cv2.bitwise_not(mask)

    def auto_detect_mask_regions(self, frames: List[np.ndarray], threshold_var: float = 1000.0) -> List[ROI]:
        """
        自动检测需要屏蔽的高方差区域（广告屏等）

        通过分析多帧的方差，找出方差持续较高的区域

        Args:
            frames: 帧序列
            threshold_var: 方差阈值

        Returns:
            检测到的屏蔽区域列表
        """
        if len(frames) < 10:
            return []

        # 计算平均方差图
        gray_frames = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
        mean_frame = np.mean(gray_frames, axis=0)

        # 计算方差
        var_frame = np.var(gray_frames, axis=0)

        # 找出高方差区域
        high_var_mask = (var_frame > threshold_var).astype(np.uint8) * 255

        # 形态学处理
        kernel = np.ones((15, 15), np.uint8)
        high_var_mask = cv2.morphologyEx(high_var_mask, cv2.MORPH_CLOSE, kernel)
        high_var_mask = cv2.morphologyEx(high_var_mask, cv2.MORPH_OPEN, kernel)

        # 找轮廓
        contours, _ = cv2.findContours(high_var_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        mask_regions = []
        for i, contour in enumerate(contours):
            x, y, w, h = cv2.boundingRect(contour)

            # 过滤太小的区域
            if w > 50 and h > 50:
                roi = ROI(
                    id=f"auto_mask_{i}",
                    name=f"自动屏蔽区{i + 1}",
                    type="mask",
                    x=x,
                    y=y,
                    width=w,
                    height=h,
                    color=(128, 128, 128)
                )
                mask_regions.append(roi)

        return mask_regions

    def draw_rois(self, frame: np.ndarray, show_labels: bool = True) -> np.ndarray:
        """
        在帧上绘制所有ROI

        Args:
            frame: 输入帧
            show_labels: 是否显示标签

        Returns:
            绘制后的帧
        """
        result = frame.copy()

        for roi in self._rois:
            if not roi.enabled:
                continue

            color = roi.color
            x1, y1 = roi.x, roi.y
            x2, y2 = roi.x + roi.width, roi.y + roi.height

            # 绘制矩形
            if roi.type == 'door':
                # 门缝用虚线
                cv2.rectangle(result, (x1, y1), (x2, y2), color, 2)
            elif roi.type == 'mask':
                # 屏蔽区域用半透明填充
                overlay = result.copy()
                cv2.rectangle(overlay, (x1, y1), (x2, y2), color, -1)
                cv2.addWeighted(overlay, 0.3, result, 0.7, 0, result)
                cv2.rectangle(result, (x1, y1), (x2, y2), color, 1)
            else:
                # 检测区域用实线
                cv2.rectangle(result, (x1, y1), (x2, y2), color, 2)

            # 绘制标签
            if show_labels:
                label = roi.name
                label_size = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)[0]
                cv2.rectangle(result, (x1, y1 - label_size[1] - 4), (x1 + label_size[0], y1), color, -1)
                cv2.putText(result, label, (x1, y1 - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        return result

    def to_dict(self) -> dict:
        """序列化为字典"""
        return {
            'rois': [roi.to_dict() for roi in self._rois],
            'frame_shape': self._frame_shape
        }

    def to_json(self) -> str:
        """序列化为JSON"""
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def from_dict(self, data: dict):
        """从字典加载"""
        self._rois = [ROI.from_dict(r) for r in data.get('rois', [])]
        if 'frame_shape' in data:
            self._frame_shape = tuple(data['frame_shape'])
        self._mask_dirty = True

    def from_json(self, json_str: str):
        """从JSON加载"""
        data = json.loads(json_str)
        self.from_dict(data)

    def save(self, filepath: str):
        """保存到文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(self.to_json())

    def load(self, filepath: str):
        """从文件加载"""
        with open(filepath, 'r', encoding='utf-8') as f:
            self.from_json(f.read())

    def clear(self):
        """清空所有ROI"""
        self._rois.clear()
        self._mask_cache = None
        self._mask_dirty = True

    def get_all(self) -> List[ROI]:
        """获取所有ROI"""
        return self._rois.copy()
