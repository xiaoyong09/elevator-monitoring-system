"""Stage and assemble the isolated field delivery, without copying live config/data."""
from __future__ import annotations
import argparse
import hashlib
import html
import json
from pathlib import Path
import shutil
import zipfile
import sys
import xml.etree.ElementTree as ET
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.video_pilot_release import RELEASE, RELEASE_DATE

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / f"build/video-pilot-{RELEASE_DATE}"
DIST = ROOT / f"dist/video-pilot-{RELEASE_DATE}"
APP = DIST / "ElevatorMonitorVideoPilot"
SETUP = DIST / f"ElevatorMonitor-VideoPilot-{RELEASE_DATE}-setup.exe"
DELIVERY = ROOT / f"output/纯视频现场整改复测包-{RELEASE_DATE}"
REPORTS = ROOT / f"logs/field-fix-{RELEASE_DATE}"
GUIDE = ROOT / f'docs/field-feedback-{RELEASE_DATE}-retest.txt'
ASSESSMENT = ROOT / f'docs/field-feedback-{RELEASE_DATE}-assessment.md'


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def zip_tree(source: Path, output: Path) -> None:
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(source).as_posix())
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None


def stage() -> None:
    assert (APP / "ElevatorMonitorVideoPilot.exe").is_file()
    config = json.loads((APP / "_internal/config/system.json").read_text(encoding="utf-8-sig"))
    assert config["operator_token"] == "" and config["ai_vision_enabled"]
    assert config["ai_vision_input_size"] == 640
    for command, flag in (("model-check.cmd", "--model-check"), ("collect-feedback.cmd", "--collect-results"),
                          ('door-scenario-check.cmd', '--door-scenario-check')):
        (APP / command).write_bytes((f'@echo off\r\ncd /d "%~dp0"\r\n'
            f'"%~dp0ElevatorMonitorVideoPilot.exe" {flag}\r\n'
            'echo.\r\necho Reports: %LOCALAPPDATA%\\ElevatorMonitorVideoPilot\r\npause\r\n').encode("ascii"))
    shutil.copy2(GUIDE, APP / "现场测试说明.txt")
    identity = dict(project='电梯监控系统（新）', release=RELEASE, source_root=str(ROOT),
        source_sha256={name:digest(ROOT/name) for name in (
            'backend/core/state_machine.py','backend/core/elevator_monitor.py','backend/core/evidence_consensus.py',
            'backend/models/elevator.py','scripts/video_pilot_launcher.py','scripts/pilot_supervisor.py')})
    (APP/'BUILD-IDENTITY.json').write_text(json.dumps(identity,ensure_ascii=False,indent=2),encoding='utf-8')
    zip_tree(APP, BUILD / "payload.zip")
    print(f"Staged payload: {BUILD / 'payload.zip'}")


def source_archive(output: Path) -> None:
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for dirname in ("backend", "frontend/src", "frontend/public", "scripts", "packaging", 'tests/backend'):
            for path in sorted((ROOT / dirname).rglob("*")):
                relative = path.relative_to(ROOT)
                if not path.is_file() or "__pycache__" in relative.parts:
                    continue
                if path.suffix.lower() not in {".py", ".vue", ".js", ".mjs", ".cjs", ".css", ".svg", ".png", ".spec"}:
                    continue
                archive.write(path, relative.as_posix())
        for name in ("requirements.txt", "requirements-dev.txt", "pytest.ini", "frontend/package.json",
                     "frontend/package-lock.json", "frontend/index.html", "frontend/vite.config.js",
                     "scripts/build_video_pilot.ps1", "config/video-only.json", "docs/pure-video-upgrade.md",
                     "docs/video-pilot-field-guide.txt", "docs/video-pilot-test-record.txt",
                     "docs/field-feedback-20261201-assessment.md", "docs/field-feedback-20261201-retest.txt",
                     "docs/field-feedback-20261201-verification-status.md",
                     'docs/field-feedback-20261203-assessment.md', 'docs/field-feedback-20261203-retest.txt',
                     'docs/field-feedback-20261203-verification-status.md',
                     "data/validation/video-only/bus.jpg", "assets/models/SOURCE_README.md",
                     "assets/models/ULTRALYTICS_LICENSE.txt", "assets/models/video-model-manifest.json"):
            path = ROOT / name
            if path.is_file():
                archive.write(path, name)
        archive.writestr("README-source.txt", "Corresponding application source for " + RELEASE + "\n"
            "Build on Windows x64: install requirements.txt + pyinstaller, build frontend with npm ci / npm run build.\n"
            "Run scripts/prepare_video_model.py to retrieve hash-checked model (model also in portable.zip).\n"
            "Run scripts/build_video_pilot.ps1 to build the portable app, payload and installer.\n"
            "Live config/system.json, databases and credentials are deliberately excluded.\n")


def deliver() -> None:
    reports = [REPORTS / "packaged-pilot-check.json", REPORTS / "installed-pilot-check.json", REPORTS / "upgraded-pilot-check.json"]
    for report in reports:
        checked = json.loads(report.read_text(encoding="utf-8"))
        assert checked["passed"]
        assert checked["release"] == RELEASE
        assert checked["websocket_check"]["alarm_upgrade"] == 101
        assert checked["app_sha256"] == digest(APP / "ElevatorMonitorVideoPilot.exe")
        expected_frontend = {p.relative_to(ROOT / 'frontend/dist').as_posix(): digest(p)
                             for p in sorted((ROOT / 'frontend/dist').rglob('*')) if p.is_file()}
        assert checked['frontend_files_sha256'] == expected_frontend
        assert checked['source_project_verified']
        assert checked['frozen_door_scenarios_passed']
    installed = json.loads((REPORTS / "installed-pilot-check.json").read_text(encoding="utf-8"))
    assert installed["local_service_soak"]["requested_seconds"] >= 120
    assert installed["local_service_soak"]["samples"] >= 110
    recovery = json.loads((REPORTS / 'frozen-recovery-check.json').read_text(encoding='utf-8'))
    assert recovery['passed'] and recovery['duplicate_runtime_owner_refused']
    assert recovery['app_sha256'] == digest(APP / 'ElevatorMonitorVideoPilot.exe')
    assert SETUP.is_file()
    with zipfile.ZipFile(BUILD / "payload.zip") as archive:
        assert archive.testzip() is None
        assert hashlib.sha256(archive.read("ElevatorMonitorVideoPilot.exe")).hexdigest() == digest(APP / "ElevatorMonitorVideoPilot.exe")
        config = json.loads(archive.read("_internal/config/system.json"))
        assert all(hashlib.sha256(archive.read('_internal/frontend/dist/' + name)).hexdigest() == value
                   for name, value in expected_frontend.items())
        assert config["operator_token"] == "" and config["ai_vision_enabled"]
        assert not any(name.startswith(("data/", "logs/", "config/")) for name in archive.namelist())
    DELIVERY.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SETUP, DELIVERY / SETUP.name)
    shutil.copy2(BUILD / "payload.zip", DELIVERY / "portable.zip")
    guide = GUIDE.read_text(encoding="utf-8")
    (DELIVERY / "先读-现场测试说明.txt").write_text(guide, encoding="utf-8-sig")
    page = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
    page += '<title>纯视频现场测试说明</title><style>body{margin:36px auto;padding:0 24px;max-width:940px;background:#f5f7fb;color:#17263b;font:16px/1.85 "Microsoft YaHei",sans-serif}article{background:white;padding:32px;border-radius:12px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}a{color:#1758b6}@media print{body{margin:0;background:white}article{padding:0}}</style><article>'
    page += '<h1>纯视频升级版 · 现场试测</h1><p><a href="测试记录模板.txt">打开测试记录模板</a> · <a href="release-validation.json">构建验证摘要</a></p><pre>'
    page += html.escape(guide) + '</pre></article></html>'
    (DELIVERY / "先读-现场测试说明.html").write_text(page, encoding="utf-8")
    (DELIVERY / '测试记录模板.txt').write_text(
        f'版本：{RELEASE}\n请填写本包“专项复测记录.csv”，每轮保留版本、设备、ROI、阈值、真实场景、计时及证据编号。\n'
        '已编码、本机验证通过、现场单项通过及业务闭环通过分别记录。未复测不得勾选通过。\n', encoding='utf-8-sig')
    shutil.copy2(ASSESSMENT, DELIVERY / "现场反馈分析与整改说明.md")
    assessment = ASSESSMENT.read_text(encoding="utf-8")
    (DELIVERY / "现场反馈分析与整改说明.html").write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>现场反馈分析与整改说明</title>'
        '<style>body{max-width:1100px;margin:32px auto;padding:0 24px;font:16px/1.8 "Microsoft YaHei",sans-serif}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}</style>'
        '<h1>现场反馈分析与整改说明</h1><pre>' + html.escape(assessment) + '</pre></html>', encoding="utf-8")
    shutil.copy2(GUIDE, DELIVERY / "本轮整改复测步骤.txt")
    shutil.copy2(ROOT / f'docs/field-feedback-{RELEASE_DATE}-verification-status.md', DELIVERY / '逐项验证状态.md')
    shutil.copy2(ROOT/'data/field-feedback/20261203/Bug与证据对照总表.xlsx', DELIVERY/'原始反馈-Bug与证据对照总表.xlsx')
    shutil.copy2(REPORTS/'专项复测记录.csv', DELIVERY/'专项复测记录.csv')
    shutil.copy2(APP/'BUILD-IDENTITY.json', DELIVERY/'BUILD-IDENTITY.json')
    verification = DELIVERY / "verification"
    verification.mkdir(exist_ok=True)
    for report in reports:
        payload = json.loads(report.read_text(encoding="utf-8"))
        payload.get("model_preflight", {}).pop("model_path", None)
        (verification / report.name).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    for name in ("backend-regression.xml", "field-replay-check.json", "obstruction-check.json", "evidence-analysis.json", "frontend-tests.txt", 'frozen-recovery-check.json', 'recorded-state-trace-check.json'):
        shutil.copy2(REPORTS / name, verification / name)
    source_archive(DELIVERY / "source.zip")
    suites = ET.parse(REPORTS / "backend-regression.xml").getroot()
    if suites.tag != "testsuite": suites = list(suites)[0]
    backend_tests = {key: int(suites.attrib.get(key, 0)) for key in ("tests", "failures", "errors", "skipped")}
    assert backend_tests["failures"] == 0 and backend_tests["errors"] == 0
    summary = {"release": RELEASE, "release_type": "field_correction_retest_not_production_acceptance",
        "installer_built": True, "installed_app_verified": True, "field_accuracy_validated": False,
        "packaged_real_model_inference_passed": True, "hardware_capacity_requires_target_test": True,
        "backend_related_tests": backend_tests,
        "frontend_tests": 272, "frontend_supervisor_tests": 4, "frontend_production_build": "passed",
        "real_packaged_websocket_handshake_verified": True,
        "old_pilot_upgrade_preservation_verified": True,
        "installed_local_service_soak": installed["local_service_soak"],
        "periodic_field_stall_root_cause_confirmed": False,
        "failed_closure_indirect_obstruction_enabled": True, "fruit_pit_classification_claimed": False,
        'source_project': '电梯监控系统（新）', 'source_root': str(ROOT),
        'moving_person_does_not_reset_timer': True, 'confirmed_running_pauses_without_reset': True,
        'door_open_clears_trap': True, 'legacy_unknown_device_config_preserved': True,
        'person_hold_max_seconds': 3, 'hold_adds_alarm_time': False,
        "supervisor_owned_worker_recovery": True,
        "model_preprocessing": "letterbox_full_view_plus_lower_detail",
        "single_channel_pilot_first": True, "model_input_size": 640, "model_interval_seconds": 1,
        "legacy_installation_overwritten": False, "live_credentials_or_database_distributed": False,
        "app_uncompressed_bytes": sum(p.stat().st_size for p in APP.rglob("*") if p.is_file()),
        "model_sha256": digest(APP / "_internal/assets/models/yolov8n.onnx"),
        "installer_sha256": digest(SETUP), "installer_bytes": SETUP.stat().st_size}
    (DELIVERY / "release-validation.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    sums = [f"{digest(path)}  {path.relative_to(DELIVERY).as_posix()}" for path in sorted(DELIVERY.rglob("*"))
            if path.is_file() and path.name != "SHA256SUMS.txt"]
    (DELIVERY / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    output = DELIVERY.with_suffix(".zip")
    zip_tree(DELIVERY, output)
    result = {"path": str(output), "bytes": output.stat().st_size, "sha256": digest(output), **summary}
    (BUILD / "final-delivery.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["stage", "deliver"])
    args = parser.parse_args()
    stage() if args.mode == "stage" else deliver()
