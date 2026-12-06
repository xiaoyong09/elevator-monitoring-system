from __future__ import annotations

import argparse
import shutil
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
OUTPUT_DOC_DIR = ROOT / "output" / "doc"

DEFAULT_DELIVERY_DIR = Path(r"E:\电梯监控系统-现场交付包-20260419")


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def build_manifest_lines(delivery_dir: Path) -> list[str]:
    return [
        "电梯监控系统现场交付清单",
        f"生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}",
        f"交付目录：{delivery_dir}",
        "",
        "目录说明：",
        "01-文档：现场部署说明书、问题记录表、Markdown 源文档",
        "02-安装包版：双击安装版 EXE",
        "03-绿色版压缩包：可发给不会安装的现场人员",
        "04-绿色版目录：已解压好的绿色版",
        "05-附加文档：已有 PDF / MD 辅助说明",
        "",
        "现场要求：",
        "1. 先读现场部署安装测试说明书，再操作安装或解压。",
        "2. 现场测试时同步填写现场测试问题记录表。",
        "3. 所有异常都要保留时间、截图、diagnostics 和复测结论。",
    ]


def assemble(delivery_dir: Path) -> Path:
    manual_doc = OUTPUT_DOC_DIR / "电梯监控系统-现场部署安装测试说明书.docx"
    issue_doc = OUTPUT_DOC_DIR / "电梯监控系统-现场测试问题记录表.docx"
    setup_exe = DIST_DIR / "ElevatorMonitor-win-x64-setup.exe"
    portable_zip = DIST_DIR / "ElevatorMonitor-win-x64-portable.zip"
    portable_dir = DIST_DIR / "ElevatorMonitor"

    required_paths = [manual_doc, issue_doc, setup_exe, portable_zip, portable_dir]
    missing = [str(path) for path in required_paths if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing required artifacts:\n" + "\n".join(missing))

    if delivery_dir.exists():
        shutil.rmtree(delivery_dir)
    delivery_dir.mkdir(parents=True, exist_ok=True)

    doc_dir = delivery_dir / "01-文档"
    installer_dir = delivery_dir / "02-安装包版"
    portable_zip_dir = delivery_dir / "03-绿色版压缩包"
    portable_dir_target = delivery_dir / "04-绿色版目录"
    extra_dir = delivery_dir / "05-附加文档"

    copy_file(manual_doc, doc_dir / manual_doc.name)
    copy_file(issue_doc, doc_dir / issue_doc.name)
    pilot_joint_doc = ROOT / "docs" / "电梯监控系统-试点现场联调操作说明及测试验收表.docx"
    if pilot_joint_doc.exists():
        copy_file(pilot_joint_doc, doc_dir / pilot_joint_doc.name)
    copy_file(ROOT / "部署测试指南.md", doc_dir / "部署测试指南.md")
    copy_file(ROOT / "测试记录表.md", doc_dir / "测试记录表.md")

    copy_file(setup_exe, installer_dir / setup_exe.name)
    copy_file(portable_zip, portable_zip_dir / portable_zip.name)
    copy_tree(portable_dir, portable_dir_target / portable_dir.name)

    for extra_name in ["现场联调调试操作说明书_v2.pdf", "现场联调调试操作说明书.md"]:
        extra_path = ROOT / "docs" / extra_name
        if extra_path.exists():
            copy_file(extra_path, extra_dir / extra_path.name)

    manifest_path = delivery_dir / "00-交付清单.txt"
    manifest_path.write_text("\n".join(build_manifest_lines(delivery_dir)), encoding="utf-8")
    return delivery_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Assemble the field delivery package into a target directory.")
    parser.add_argument("--delivery-dir", type=Path, default=DEFAULT_DELIVERY_DIR, help="target delivery directory")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    output_dir = assemble(args.delivery_dir)
    print(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
