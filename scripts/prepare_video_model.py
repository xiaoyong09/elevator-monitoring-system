"""Download the pinned video-only model and public smoke image."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import urllib.request
import time

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "assets/models/yolov8n.onnx": "https://raw.githubusercontent.com/Hyuto/yolov8-onnxruntime-web/master/public/model/yolov8n.onnx",
    "data/validation/video-only/bus.jpg": "https://raw.githubusercontent.com/ultralytics/ultralytics/main/ultralytics/assets/bus.jpg",
    "assets/models/SOURCE_README.md": "https://raw.githubusercontent.com/Hyuto/yolov8-onnxruntime-web/master/README.md",
    "assets/models/ULTRALYTICS_LICENSE.txt": "https://raw.githubusercontent.com/ultralytics/ultralytics/main/LICENSE",
}
EXPECTED_SHA256 = {
    "assets/models/yolov8n.onnx": "505648ada344cd9f3f31e51d49c489c070819bc96cc758258a8fd51488e00579",
    "data/validation/video-only/bus.jpg": "c02019c4979c191eb739ddd944445ef408dad5679acab6fd520ef9d434bfbc63",
    "assets/models/SOURCE_README.md": "d18d95a6839a2963ffa46f9edef229fed8da06f10533ebdcca0160508bc01d5f",
}


def main():
    manifest = []
    for relative, url in ASSETS.items():
        target = ROOT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        expected = EXPECTED_SHA256.get(relative)
        if target.is_file() and expected and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            payload = target.read_bytes()
        else:
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(url, timeout=20) as response:
                        payload = response.read()
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(1)
        if target.suffix == ".onnx" and len(payload) < 1_000_000:
            raise ValueError("Downloaded model is too small")
        if expected and hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError(f"Checksum changed for {relative}; review the model source before replacing it")
        target.write_bytes(payload)
        item = {"path": relative, "url": url, "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest()}
        manifest.append(item)
        print(json.dumps(item), flush=True)
    (ROOT / "assets/models/video-model-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
