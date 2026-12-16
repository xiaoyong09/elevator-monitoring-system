"""ONNX Runtime GPU/DirectML/OpenVINO accelerator probe & multi-stream batch engine."""

from __future__ import annotations

import importlib
import os
from typing import Any

import cv2
import numpy as np


RUNTIME_PROVIDERS = {
    "ort_cpu": "CPUExecutionProvider",
    "directml": "DmlExecutionProvider",
    "openvino": "OpenVINOExecutionProvider",
}


class PersonSession:
    """One exclusively leased FP32 session. The caller supplies the original letterbox tensor."""

    def __init__(self, model_path, size, runtime):
        ort = importlib.import_module("onnxruntime")
        provider = RUNTIME_PROVIDERS[runtime]
        if provider not in ort.get_available_providers():
            raise RuntimeError("provider_unavailable")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.enable_mem_pattern = runtime != "directml"
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(model_path, options, providers=[provider])
        self.session.disable_fallback()
        if self.session.get_providers()[:1] != [provider]:
            raise RuntimeError("provider_inactive")
        inputs = self.session.get_inputs()
        if len(inputs) != 1 or inputs[0].type != "tensor(float)" or inputs[0].shape != [1, 3, size, size]:
            raise ValueError("unexpected_person_tensor")
        self.name = inputs[0].name
        self.runtime = runtime

    def forward_blob(self, tensor):
        output = self.session.run(None, {self.name: tensor})[0]
        if (output.ndim != 3 or output.shape[0] != 1 or min(output.shape[1:]) not in (84, 85)
                or not np.isfinite(output).all()):
            raise ValueError("invalid_person_output")
        return output


def detect_accelerator_capabilities() -> dict[str, Any]:
    """Inspect available hardware inference providers without failing when optional packages are absent."""
    ort_installed = False
    ort_version = None
    available_providers: list[str] = []

    try:
        ort = importlib.import_module("onnxruntime")
        ort_installed = True
        ort_version = getattr(ort, "__version__", None)
        available_providers = list(ort.get_available_providers())
    except Exception:
        ort_installed = False

    has_cuda = "CUDAExecutionProvider" in available_providers
    has_dml = "DmlExecutionProvider" in available_providers
    has_openvino = "OpenVINOExecutionProvider" in available_providers

    if has_cuda:
        recommended_provider = "CUDAExecutionProvider"
        suggested_max_streams = 32
    elif has_dml:
        recommended_provider = "DmlExecutionProvider"
        suggested_max_streams = 24
    elif has_openvino:
        recommended_provider = "OpenVINOExecutionProvider"
        suggested_max_streams = 16
    elif ort_installed:
        recommended_provider = "CPUExecutionProvider"
        suggested_max_streams = 8
    else:
        recommended_provider = "opencv_dnn_cpu"
        suggested_max_streams = 4

    cpu_count = os.cpu_count() or 4
    return {
        "onnxruntime_installed": ort_installed,
        "onnxruntime_version": ort_version,
        "available_providers": available_providers,
        "hardware_accelerated": has_cuda or has_dml or has_openvino,
        "recommended_provider": recommended_provider,
        "suggested_max_streams": min(32, max(suggested_max_streams, cpu_count // 2)),
        "opencv_version": getattr(cv2, "__version__", "unknown"),
        "batch_inference_supported": ort_installed,
    }


class OnnxRuntimeBatchEngine:
    """Supports batched multi-camera inference using ONNX Runtime when installed, with explicit fallback status."""

    def __init__(self, model_path: str, *, input_size: int = 320, preferred_providers: list[str] | None = None):
        self.model_path = str(model_path or "")
        self.input_size = max(160, min(1280, int(input_size)))
        self.preferred_providers = preferred_providers
        self._session = None
        self._input_name = None
        self._provider = "unloaded"
        self._error = ""

    def load(self) -> bool:
        if self._session is not None:
            return True
        try:
            ort = importlib.import_module("onnxruntime")
        except Exception as exc:
            self._error = f"onnxruntime_unavailable:{exc}"
            return False

        providers = self.preferred_providers or [
            p
            for p in (
                "CUDAExecutionProvider",
                "DmlExecutionProvider",
                "OpenVINOExecutionProvider",
                "CPUExecutionProvider",
            )
            if p in ort.get_available_providers()
        ]
        if not providers:
            providers = ["CPUExecutionProvider"]

        self._session = ort.InferenceSession(self.model_path, providers=providers)
        self._input_name = self._session.get_inputs()[0].name
        active = self._session.get_providers()
        self._provider = active[0] if active else "CPUExecutionProvider"
        return True

    @property
    def active_provider(self) -> str:
        return self._provider

    @property
    def load_error(self) -> str:
        return self._error

    def preprocess_batch(self, frames: list[np.ndarray]) -> np.ndarray:
        size = self.input_size
        batch = []
        for frame in frames:
            resized = cv2.resize(frame, (size, size), interpolation=cv2.INTER_LINEAR)
            rgb = resized[:, :, ::-1].astype(np.float32) / 255.0
            chw = np.transpose(rgb, (2, 0, 1))
            batch.append(chw)
        return np.ascontiguousarray(np.stack(batch, axis=0), dtype=np.float32)

    def infer_batch(self, frames: list[np.ndarray]) -> dict[str, Any]:
        if not frames:
            return {"provider": self._provider, "batch_size": 0, "outputs": []}
        if not self.load():
            raise RuntimeError(self._error or "onnxruntime_session_not_loaded")
        tensor = self.preprocess_batch(frames)
        outputs = self._session.run(None, {self._input_name: tensor})
        return {
            "provider": self._provider,
            "batch_size": len(frames),
            "outputs": outputs,
        }
