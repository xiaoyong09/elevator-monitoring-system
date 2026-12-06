"""Create a separate, traceable rectification workbook without altering field evidence."""
from pathlib import Path
import csv
import hashlib
import json
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.video_pilot_release import RELEASE


def main():
    output = ROOT / "logs/field-fix-20261126"
    output.mkdir(parents=True, exist_ok=True)
    source = ROOT / "data/field-feedback/20261126"
    original = json.loads((source / "workbook-extracted.json").read_text(encoding="utf-8"))
    issues = [r for r in original["Bug与证据汇总"][2:11] if r[0]]
    fixes = {
        "BUG-01": ("P0", "打包缺依赖，已确认", "加入 WebSocket 依赖/构建阻断/显式后端/启动真实握手/心跳/退避重连", "已修代码；安装后验证见报告；现场复测待做", "RT-01：101 + ping/pong + 实时新报警", "HTTP 200 不能替代 WebSocket 101"),
        "BUG-02": ("P1", "ROI 开闭不可分，现场已调整", "保留有效门区；不覆盖机位坐标，开闭双态复核", "保留现场修复；待复测", "RT-02：开关各 5 次、方差范围与光照", "不得跨机位照抄 door 坐标"),
        "BUG-03": ("P1", "输入拉伸及模型误分类风险", "等比例补边＋下部视图，分类 NMS；不把物体改成人", "静态图改善；连续误判帧待提供", "RT-08/10：原误报片段、空轿厢对照", "原 BUG03 静态图旧逻辑也能识别人"),
        "BUG-04": ("P1", "广告屏等非人员分类", "保留 mask；非人员不作有人证据；明确计数范围", "规则保留；现场持续验证", "RT-10：空轿厢广告轮播至少 30 分钟", "mask 不得遮住实际站立/低位人员"),
        "BUG-05": ("P1", "同步工作阻塞主循环的风险已确认；现场唯一根因未确认", "工单/语音/写库移到线程池；慢 WS 发送超时", "已修风险点；阻塞任务集成测试通过", "RT-11：多个周期 HTTP/WS/负载与耗时", "1363 次 HTTP 全正常不覆盖其他超时时段"),
        "BUG-06": ("P0", "短时恢复与复核容错不匹配已确认；周期卡顿来源待定位", "已有候选短暂停存 ≤15s，恢复完整复核后续计；不计中断时间；新增脱敏耗时诊断", "恢复逻辑回归通过；现场卡顿未结案", "RT-03/04/05/11：90 秒阈值三次及失效对照", "124 unavailable 样本的 submitted_at 年龄均 <3s，不能认定全是过期"),
        "BUG-07": ("P0", "closing 连续帧错误置 unknown，已确认", "连续 closing 保相位，闭合仅计一次完整周期", "六周期/多 closing 帧回归通过；待现场复测", "RT-06：窗口 3 周期、冷却与不完整周期", "冷却期间不要求每次新报警"),
        "挡门成功": ("P1", "成功项，需防回归", "保持原 doorway/静止目标/60s 行为", "既有相关回归通过；现场再验证", "RT-07：经过者负例、静止目标正例", "避免实际阻碍门安全机构"),
        "D项-低位漏检": ("P0", "低位识别能力不足，预处理可改善", "等比例补边＋下部重叠视图去重，模型/阈值不变", "单图 0.5401→0.5767；持续识别待验证", "RT-08：每姿势 30～60 秒并保留原片", "仅刚过 0.55，不能宣称问题彻底解决"),
        "D项-多人少计": ("P1", "遮挡与真实总人数不可直接等同", "分类 NMS、双视图去重；显示检出人数可能少计", "三人启动图检出3；遮挡连续片段待补", "RT-09：1/2/3 人分离与部分遮挡对照", "05-多人遮挡.jpg 实际为空轿厢，不可作三人样本"),
    }
    # Include all ten field issue/success rows (the last item sits after row 11).
    issues = [r for r in original["Bug与证据汇总"][2:] if r[0] in fixes]
    wb = Workbook()
    overview = wb.active
    overview.title = "使用说明"
    overview.append(["项目", "内容"])
    for row in [
        ("版本", RELEASE), ("日期", "2026-11-26"),
        ("状态含义", "代码修复/本机验证与现场关闭分开。所有现场复测栏初始为待复测，不能仅凭本机通过关闭问题。"),
        ("证据范围", "问题表、CSV、静态截图；没有连续录像，daemon.log 为空。原证据未修改。"),
        ("关键未结案项", "周期卡顿根因、低位连续漏检、多人遮挡精确人数、长期无人误报率。"),
        ("填写方式", "在整改清单的现场复测结果/结论/回传证据栏填写；复测记录每事件一行，模板行可复制。"),
        ("对时", "记录摄像机时钟、电脑时间和时区，说明偏差。"),
        ("隐私", "设备代号化；不填写密码、令牌、完整 RTSP 或现场数据库。"),
        ("计算与公式", "本清单以文字状态和原始测量记录为主，无公式、无推断的准确率。"),
    ]:
        overview.append(row)
    sheet = wb.create_sheet("整改清单")
    sheet.append(["原编号", "问题", "优先级", "证据判断", "整改措施", "本机处理状态", "现场复测步骤", "限制/证据缺口", "现场复测结果", "现场结论", "回传证据编号"])
    for row in issues:
        priority, cause, fix, status, test, limitation = fixes[row[0]]
        sheet.append([row[0], row[1], priority, cause, fix, status, test, limitation, "", "待复测", ""])
    validation = DataValidation(type="list", formula1='"待复测,通过,不通过,证据不足,需持续观察"')
    sheet.add_data_validation(validation)
    validation.add("J2:J11")
    tests = wb.create_sheet("复测记录")
    tests.append(["设备代号", "版本", "用例编号", "时间与时区", "实际参数/路数", "真实人数/门/运行状态", "预期", "实际计时/共识/延时", "CPU/内存/帧龄", "结论", "录像/诊断编号", "备注"])
    for index in range(1, 12):
        tests.append(["", RELEASE, f"RT-{index:02}", "", "", "", "见本轮整改复测步骤.txt", "", "", "待复测", "", ""])
    images = wb.create_sheet("原图对比与证据限制")
    images.append(["样本", "旧预处理最大人员分数", "修复后最大人员分数", "修复后检出人数", "≥0.55人数", "范围说明"])
    image_report = json.loads((output / "field-image-check.json").read_text(encoding="utf-8"))
    for row in image_report["results"]:
        note = "单张全图，不等价现场ROI或连续准确率"
        if row["sample"] == "05-多人遮挡.jpg": note = "空轿厢，非三人阳性样本"
        if row["sample"] == "04-低位.jpg": note += "；分数仅略高于阈值，必须持续复测"
        images.append([row["sample"], row["previous_person_confidence"], row["fixed_person_confidence"], row["fixed_person_count"], row["fixed_confirmed_at_0_55"], note])
    source_sheet = wb.create_sheet("原反馈摘录")
    source_sheet.append(["原编号", "名称", "原现场状态", "现场现象", "附件提出的根因（待核实）", "证据", "文件清单"])
    for row in issues:
        source_sheet.append([row[0], row[1], row[2], row[3], row[4], row[5], row[9]])
    for ws in wb:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="183B57")
        for row in ws.iter_rows(min_row=2):
            ws.row_dimensions[row[0].row].height = 105 if ws.title in {"整改清单", "原反馈摘录"} else 65
            for cell in row:
                cell.font = Font(name="Microsoft YaHei", size=10)
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if cell.row % 2 == 0: cell.fill = PatternFill("solid", fgColor="F1F5F9")
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 25
        ws.sheet_view.zoomScale = 75
    overview.column_dimensions["A"].width = 20
    overview.column_dimensions["B"].width = 100
    for column in ("D", "E", "F", "G", "H", "I", "K"):
        sheet.column_dimensions[column].width = 45
    source_sheet.column_dimensions["D"].width = 65
    source_sheet.column_dimensions["E"].width = 65
    images.column_dimensions["F"].width = 65
    target = output / "现场问题整改与复测清单.xlsx"
    wb.save(target)
    verified = load_workbook(target, data_only=False)
    assert verified["整改清单"].max_row == 11
    assert not any(c.data_type == "e" for s in verified for row in s for c in row)
    summary = {"release": RELEASE, "source": "user-provided field evidence workbook and archive, received 2026-11-26",
               "csv_observations": image_report["csv_observations"],
               "limitations": ["no continuous recording supplied", "daemon.log empty", "pose labels include transitions",
                               "05-多人遮挡.jpg is an empty cabin", "periodic field stall source unconfirmed"],
               "evidence_files": [{"name": p.relative_to(source).as_posix(), "bytes": p.stat().st_size,
                                   "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                                  for p in sorted(source.rglob("*")) if p.is_file() and p.name not in {"evidence-contact.jpg", "workbook-extracted.json"}]}
    (output / "evidence-analysis.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
