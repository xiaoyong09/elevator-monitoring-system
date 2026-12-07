"""
Hot-update patch builder, remote pusher, and local transactional applier.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
import zipfile


REPO_ROOT = Path(__file__).resolve().parents[1]
PROTECTED_TOP_DIRS = {"data", "config", "logs", "backups", "hot_updates"}


def _default_version(prefix: str) -> str:
    return f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_frontend_patch(
    dist_dir: Path | None = None,
    output_path: Path | None = None,
    *,
    version: str = "",
) -> dict:
    resolved_dist = (dist_dir or (REPO_ROOT / "frontend" / "dist")).resolve()
    if not (resolved_dist / "index.html").is_file():
        raise FileNotFoundError(f"前端构建产物不存在: {resolved_dist / 'index.html'}")

    patch_version = version.strip() or _default_version("ui")
    out_file = (
        output_path or (REPO_ROOT / "build" / "hot-updates" / f"frontend-patch-{patch_version}.zip")
    ).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)

    files = sorted(path for path in resolved_dist.rglob("*") if path.is_file())
    manifest = {
        "kind": "frontend",
        "version": patch_version,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "file_count": len(files),
    }

    with zipfile.ZipFile(out_file, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("hot-update-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        for file_path in files:
            rel = file_path.relative_to(resolved_dist).as_posix()
            archive.write(file_path, rel)

    sha256 = _sha256_file(out_file)
    return {
        "kind": "frontend",
        "version": patch_version,
        "output": str(out_file),
        "sha256": sha256,
        "size_bytes": out_file.stat().st_size,
        "file_count": len(files),
    }


def build_bundle_patch(
    repo_root: Path | None = None,
    output_path: Path | None = None,
    *,
    version: str = "",
) -> dict:
    root = (repo_root or REPO_ROOT).resolve()
    dist_dir = root / "frontend" / "dist"
    backend_dir = root / "backend"
    if not (dist_dir / "index.html").is_file():
        raise FileNotFoundError(f"前端构建产物不存在: {dist_dir / 'index.html'}")
    if not backend_dir.is_dir():
        raise FileNotFoundError(f"后端源码目录不存在: {backend_dir}")

    patch_version = version.strip() or _default_version("bundle")
    out_file = (
        output_path or (root / "build" / "hot-updates" / f"app-patch-{patch_version}.zip")
    ).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)

    selected: list[tuple[Path, str]] = []
    for file_path in sorted(dist_dir.rglob("*")):
        if file_path.is_file():
            selected.append((file_path, file_path.relative_to(root).as_posix()))

    for file_path in sorted(backend_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel_parts = file_path.relative_to(backend_dir).parts
        if "__pycache__" in rel_parts or file_path.suffix == ".pyc":
            continue
        if rel_parts and rel_parts[0] == "tests":
            continue
        selected.append((file_path, file_path.relative_to(root).as_posix()))

    manifest = {
        "kind": "bundle",
        "version": patch_version,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "file_count": len(selected),
    }
    with zipfile.ZipFile(out_file, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("hot-update-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        for src, arcname in selected:
            archive.write(src, arcname)

    return {
        "kind": "bundle",
        "version": patch_version,
        "output": str(out_file),
        "sha256": _sha256_file(out_file),
        "size_bytes": out_file.stat().st_size,
        "file_count": len(selected),
    }


def push_frontend_patch(
    package_path: Path,
    target_url: str,
    *,
    operator_token: str = "",
    expected_sha256: str = "",
    timeout_seconds: float = 30.0,
) -> dict:
    resolved_pkg = Path(package_path).resolve()
    if not resolved_pkg.is_file():
        raise FileNotFoundError(f"补丁包不存在: {resolved_pkg}")

    zip_bytes = resolved_pkg.read_bytes()
    sha256 = expected_sha256.strip() or hashlib.sha256(zip_bytes).hexdigest()
    query = urlencode({"filename": resolved_pkg.name, "expected_sha256": sha256})
    endpoint = f"{target_url.rstrip('/')}/api/system/hot-update/frontend?{query}"

    headers = {"Content-Type": "application/zip"}
    if operator_token.strip():
        headers["X-Operator-Token"] = operator_token.strip()

    req = Request(endpoint, data=zip_bytes, headers=headers, method="POST")
    opener = build_opener(ProxyHandler({}))
    with opener.open(req, timeout=timeout_seconds) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait_health(health_url: str, timeout_seconds: float = 15.0) -> bool:
    deadline = time.time() + timeout_seconds
    opener = build_opener(ProxyHandler({}))
    while time.time() < deadline:
        try:
            with opener.open(health_url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def _validate_rel_parts(raw_name: str) -> list[str]:
    norm = str(raw_name or "").replace("\\", "/").strip()
    if not norm or norm.startswith("/") or ":" in norm:
        raise ValueError(f"非法补丁路径: {raw_name}")
    parts = [part for part in norm.split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        raise ValueError(f"越界补丁路径: {raw_name}")
    if parts and parts[0].lower() in PROTECTED_TOP_DIRS:
        raise ValueError(f"补丁包禁止修改受保护的数据/配置目录: {raw_name}")
    return parts


def apply_local_patch(
    package_path: Path,
    app_dir: Path,
    *,
    expected_sha256: str = "",
    health_url: str = "",
    health_timeout: float = 15.0,
) -> dict:
    resolved_pkg = Path(package_path).resolve()
    resolved_app = Path(app_dir).resolve()
    if not resolved_pkg.is_file():
        raise FileNotFoundError(f"补丁包不存在: {resolved_pkg}")

    actual_sha = _sha256_file(resolved_pkg)
    if expected_sha256.strip() and actual_sha.lower() != expected_sha256.strip().lower():
        raise ValueError("本地补丁 SHA256 校验失败")

    backup_root = resolved_app / "backups" / f"hot-patch-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    backed_up: list[Path] = []
    created: list[Path] = []

    with zipfile.ZipFile(resolved_pkg, "r") as archive:
        entries: list[tuple[zipfile.ZipInfo, list[str]]] = []
        for info in archive.infolist():
            if info.is_dir():
                continue
            parts = _validate_rel_parts(info.filename)
            if parts == ["hot-update-manifest.json"]:
                continue
            entries.append((info, parts))

        for info, parts in entries:
            dest = (resolved_app.joinpath(*parts)).resolve()
            if not dest.is_relative_to(resolved_app):
                raise ValueError(f"越界目标路径: {info.filename}")
            if dest.exists():
                backup_target = backup_root.joinpath(*parts)
                backup_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, backup_target)
                backed_up.append(dest)
            else:
                created.append(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.read(info))

    rolled_back = False
    if health_url.strip() and not _wait_health(health_url.strip(), timeout_seconds=health_timeout):
        rolled_back = True
        for created_file in created:
            if created_file.is_file():
                created_file.unlink()
        for orig_dest in backed_up:
            rel = orig_dest.relative_to(resolved_app)
            src_bak = backup_root / rel
            if src_bak.is_file():
                orig_dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_bak, orig_dest)

    return {
        "ok": not rolled_back,
        "rolled_back": rolled_back,
        "sha256": actual_sha,
        "updated_files": len(backed_up) + len(created),
        "backup_dir": str(backup_root),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ElevatorMonitor hot-update utility")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fe = sub.add_parser("build-frontend", help="Build a frontend-only hot-update ZIP")
    p_fe.add_argument("--dist-dir", type=Path, default=None)
    p_fe.add_argument("--output", type=Path, default=None)
    p_fe.add_argument("--version", default="")

    p_bundle = sub.add_parser("build-bundle", help="Build a frontend + backend incremental patch ZIP")
    p_bundle.add_argument("--output", type=Path, default=None)
    p_bundle.add_argument("--version", default="")

    p_push = sub.add_parser("push", help="Push a frontend hot-update ZIP to a running instance")
    p_push.add_argument("package", type=Path)
    p_push.add_argument("--url", default="http://127.0.0.1:8000")
    p_push.add_argument("--token", default="")
    p_push.add_argument("--sha256", default="")

    p_local = sub.add_parser("apply-local", help="Apply a patch locally with backup and health-check rollback")
    p_local.add_argument("package", type=Path)
    p_local.add_argument("--app-dir", type=Path, required=True)
    p_local.add_argument("--sha256", default="")
    p_local.add_argument("--health-url", default="")

    args = parser.parse_args(argv)
    if args.command == "build-frontend":
        result = build_frontend_patch(args.dist_dir, args.output, version=args.version)
    elif args.command == "build-bundle":
        result = build_bundle_patch(REPO_ROOT, args.output, version=args.version)
    elif args.command == "push":
        result = push_frontend_patch(
            args.package,
            args.url,
            operator_token=args.token,
            expected_sha256=args.sha256,
        )
    elif args.command == "apply-local":
        result = apply_local_patch(
            args.package,
            args.app_dir,
            expected_sha256=args.sha256,
            health_url=args.health_url,
        )
    else:
        return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
