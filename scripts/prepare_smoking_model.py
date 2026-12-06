"""Fetch a pinned experimental ONNX model; never enables detection or speech."""
from pathlib import Path
import hashlib
import base64
import json
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'alihassanml/Smoking-detection-yolo11'
REVISION = 'bbef478fad3d6d18e4a18bf02fadce1a09f55e15'
SHA256 = 'ddc8cae492f0c28e1ccbadb11560de49b436dd4544f4382a361d3b047f02f38f'


def fetch_api_file(path):
    url = (f'https://api.github.com/repos/{REPOSITORY}/git/blobs/1366c8f1dd431b6fd04359886f3efa5a0ac1037e'
           if path == 'best.onnx' else f'https://api.github.com/repos/{REPOSITORY}/contents/{path}?ref={REVISION}')
    request = urllib.request.Request(url, headers={'User-Agent': 'elevator-model-preparation'})
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read(20*1024*1024))
    if result.get('encoding') != 'base64':
        raise ValueError('unexpected_download_format')
    return base64.b64decode(result['content'])


def prepare(destination=None):
    folder = Path(destination) if destination else ROOT / 'assets/models/smoking'
    folder.mkdir(parents=True, exist_ok=True)
    base = f'https://raw.githubusercontent.com/{REPOSITORY}/{REVISION}/'
    target = folder / 'smoking.onnx'
    if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != SHA256:
        blob = fetch_api_file('best.onnx')
        if hashlib.sha256(blob).hexdigest() != SHA256:
            raise ValueError('模型SHA256不符，未安装')
        temporary = folder / 'smoking.onnx.download'
        temporary.write_bytes(blob)
        temporary.replace(target)
    for filename in ('LICENSE', 'README.md'):
        (folder / ('upstream-'+filename)).write_bytes(fetch_api_file(filename))
    provenance = dict(repository=REPOSITORY, revision=REVISION, url=base+'best.onnx',
        sha256=SHA256, original_labels=['Smooking'], output_format='yolo_v8', input_size=640,
        status='experimental_not_field_validated', upstream_declared_license='MIT',
        note='上游声明不替代对训练数据及基础模型权利的核查；后续分发前复核。仅表示疑似吸烟候选，未验证电梯准确率。')
    (folder / 'source.json').write_text(json.dumps(provenance, ensure_ascii=False, indent=2), encoding='utf-8')
    return provenance


if __name__ == '__main__':
    print(json.dumps(prepare(), ensure_ascii=False, indent=2))
