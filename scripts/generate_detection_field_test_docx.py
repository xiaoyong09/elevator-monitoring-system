from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from field_docx_common import add_bullets, add_cover, add_numbered, add_table, add_toc_paragraph, create_document
from docx.shared import Cm


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "doc"
OUTPUT_PATH = OUTPUT_DIR / "电梯监控系统-现场测试方案与识别验证记录表.docx"


ARCHITECTURE_ROWS = [
    ["层级", "代码位置 / 模块", "当前作用", "现场测试关注点"],
    ["统一入口", "backend/main.py", "FastAPI 服务，挂载前端静态文件、健康检查、预检接口和现场文档下载", "首页、/health、/docs、deployment-readiness 是否可访问"],
    ["电梯编排", "backend/services/elevator_service.py", "管理电梯配置、启动监控线程、创建报警、保存截图和证据帧", "启动/停止监控、报警后是否生成记录、截图和工单"],
    ["识别核心", "backend/core/elevator_monitor.py", "串联门检测、运动检测、人员检测、楼层显示变化和状态机", "实时统计中的门状态、门缝方差、光流、人员置信度是否与现场一致"],
    ["门状态", "backend/core/door_detector.py", "基于门缝 ROI 像素方差和迟滞阈值判断开关门", "开门、关门、半开门三种基线必须先验证"],
    ["运动状态", "backend/core/motion_detector.py", "光流为主、帧差为辅，过滤纯光照变化", "人员动作是否被误判为轿厢运行，必要时调高光流阈值"],
    ["报警状态机", "backend/core/state_machine.py", "IDLE、RUNNING、SUSPECT、ALARM 四态流转，控制困人和挡门触发", "阈值、连续帧、关门稳定时间和报警冷却是否符合现场预期"],
    ["前端页面", "frontend/src/views", "监控大屏、电梯管理、详情、参数配置、报警、工单、设置", "现场人员是否能按页面完成最小闭环操作"],
    ["验证工具", "scripts/validation_summary.py", "根据人工标注样本计算召回、准确率、精确率和误报率", "必须有真实或可回放样本，样本不足时不能宣称识别率"],
]


READINESS_ROWS = [
    ["判断项", "当前具备情况", "结论"],
    ["安装包/绿色版构建链路", "已有 PyInstaller 规格、绿色版目录、安装包脚本、文档拷贝脚本", "满足打包试测条件"],
    ["页面和基础业务", "电梯、报警、工单、责任人、设置、诊断、抓拍页面均已实现", "可做现场功能试跑"],
    ["RTSP 接入", "支持 OpenCV/FFmpeg 打开 RTSP，并有海康、大华、萤石地址提示和重连诊断", "需依赖现场真实摄像机验证"],
    ["ROI 与校准", "支持门缝区、屏蔽区、人员检测区、楼层显示区、自动校准和门状态基线确认", "可测，但必须现场标定"],
    ["挡门识别", "门开持续超过 door_block_time 触发，已有报警记录和截图留档", "可测功能与初步准确性"],
    ["困人识别", "门关、静止、有人员进入 SUSPECT，超过 suspect_threshold 触发 ALARM", "可测功能与初步准确性"],
    ["低误报验证", "已有 manifest 和统计脚本，可统计 false_positive_rate", "需要足够负样本和连续观察，当前不能直接宣称低误报"],
    ["语音链路", "本机 TTS 与摄像机外放能力分开预检", "本机语音可测；摄像机外放取决于厂商适配和现场设备"],
    ["正式验收口径", "测试工具具备，真实标注样本不足", "适合现场试运行，不适合直接承诺固定识别率"],
]


MINIMUM_SETUP_ROWS = [
    ["项目", "要求", "现场填写"],
    ["测试地点", "楼栋、单元、电梯编号、摄像机位置明确", ""],
    ["摄像机", "RTSP 已用 VLC 或厂家工具验证，可稳定播放 10 分钟以上", ""],
    ["部署方式", "安装版 / 绿色版，运行目录可写，Windows 不自动睡眠", ""],
    ["电梯配置", "已新增电梯，填写 RTSP、厂商、型号、责任人、是否有音频", ""],
    ["ROI", "门缝区、屏蔽区、人员检测区已保存；有楼层显示时建议标定楼层显示区", ""],
    ["门状态基线", "开门、关门、半开门各截屏一次，记录方差和系统门状态", ""],
    ["自动校准", "采样成功并保存；若失败，记录 diagnostics 和失败原因", ""],
    ["日志证据", "允许保存截图、抓拍、diagnostics、报警记录和测试表", ""],
]


DOOR_BASELINE_ROWS = [
    ["状态", "人工观察", "门缝方差", "系统门状态", "截图/证据路径", "结论"],
    ["完全关门", "", "", "", "", "通过 / 待调参"],
    ["完全开门", "", "", "", "", "通过 / 待调参"],
    ["半开 / 有人经过门口", "", "", "", "", "通过 / 待调参"],
    ["光照变化 / 广告屏变化", "", "", "", "", "通过 / 待加屏蔽区"],
]


DOOR_BLOCK_CASE_ROWS = [
    ["编号", "场景", "期望", "系统结果", "触发时间", "证据路径", "结论"],
    ["DB-P1", "门开启，人员或物体持续挡门超过阈值", "触发挡门报警/提醒", "", "", "", ""],
    ["DB-P2", "门开启但很快恢复关闭，小于阈值", "不报警", "", "", "", ""],
    ["DB-P3", "门开启期间有正常上下客，未超过阈值", "不报警", "", "", "", ""],
    ["DB-N1", "关门状态下轿厢内有人活动", "不触发挡门", "", "", "", ""],
    ["DB-N2", "摄像机画面轻微抖动或光照变化", "不触发挡门", "", "", "", ""],
]


TRAP_CASE_ROWS = [
    ["编号", "场景", "期望", "系统结果", "触发时间", "证据路径", "结论"],
    ["TR-P1", "门关闭，轿厢静止，人员在检测区内持续超过困人阈值", "触发困人报警", "", "", "", ""],
    ["TR-P2", "门关闭，人员较少动作但未离开检测区", "进入疑似并最终报警", "", "", "", ""],
    ["TR-N1", "门关闭后电梯正常运行，有明显运行光流或楼层变化", "不触发困人", "", "", "", ""],
    ["TR-N2", "门关闭，空轿厢静止超过阈值", "不触发困人", "", "", "", ""],
    ["TR-N3", "门打开或正在上下客", "不触发困人", "", "", "", ""],
]


FALSE_POSITIVE_ROWS = [
    ["观察段", "时长", "现场真实状态", "报警数量", "误报数量", "主要原因", "处理结论"],
    ["正常上下客高峰", "30 分钟", "无困人、无持续挡门", "", "", "", ""],
    ["空轿厢静止", "30 分钟", "无人、门正常", "", "", "", ""],
    ["有人短暂停留", "30 分钟", "人员进出但无困人", "", "", "", ""],
    ["光照/广告屏变化", "30 分钟", "无真实报警", "", "", "", ""],
    ["连续试运行", "不少于 2 小时", "按现场实际记录", "", "", "", ""],
]


METRIC_ROWS = [
    ["指标", "计算方式", "最低样本要求", "本轮结果", "结论"],
    ["召回率 recall", "TP / (TP + FN)", "每类正样本不少于 5 个；建议逐步累计到 30 个以上", "", ""],
    ["精确率 precision", "TP / (TP + FP)", "必须包含真实误报观察", "", ""],
    ["准确率 accuracy", "(TP + TN) / 全部样本", "正负样本都要有，否则参考意义很弱", "", ""],
    ["误报率 false_positive_rate", "FP / (TN + FP)", "负样本不少于 5 个；低误报结论建议连续观察支撑", "", ""],
    ["漏报率 false_negative_rate", "FN / (TP + FN)", "正样本需覆盖不同人员姿态、光照和门状态", "", ""],
]


FINAL_CHECK_ROWS = [
    ["确认项", "通过标准", "现场结果"],
    ["构建验证", "后端测试、前端测试、前端构建、安装包构建均通过", ""],
    ["启动验证", "安装后首页、/health、/docs 可访问", ""],
    ["最小闭环", "新增电梯、启动监控、抓拍、ROI、校准、报警、处理记录均可完成", ""],
    ["挡门验证", "至少 1 个正样本触发，至少 2 个负样本不误报", ""],
    ["困人验证", "至少 1 个正样本触发，至少 2 个负样本不误报", ""],
    ["证据留档", "报警截图、diagnostics、现场测试表、统计 manifest 均已保存", ""],
    ["风险签字", "已确认当前系统为辅助预警，不替代人工应急流程", ""],
]


def add_cover_page(doc, site_name: str) -> None:
    add_cover(
        doc,
        title_lines=["电梯监控系统", "现场测试方案与识别验证记录表"],
        subtitle_lines=[
            "重点：困人识别、挡门识别、低误报观察",
            f"生成日期：{datetime.now():%Y-%m-%d %H:%M}",
            f"适用现场：{site_name or '待填写'}",
        ],
        info_rows=[
            ["项目", "说明"],
            ["文档用途", "交给现场人员按步骤测试，并把可复核证据带回研发侧"],
            ["当前定位", "辅助预警与现场联调验证系统，不替代人工应急系统"],
            ["准确率口径", "只有真实标注样本足够后，才能对外描述识别率或低误报性"],
            ["建议做法", "先完成一台电梯最小闭环，再扩展到多台和多品牌摄像机"],
        ],
        reminder="没有人工标注和证据截图的报警结果，不计入准确性结论。",
    )


def add_content(doc) -> None:
    doc.add_paragraph("一、项目当前进度结论", style="Heading 1")
    add_table(doc, READINESS_ROWS, widths_cm=[4.0, 14.0, 7.0])
    add_bullets(
        doc,
        [
            "当前版本已具备现场试运行所需的核心软件链路：配置、监控、诊断、识别、报警、证据、工单和交付打包。",
            "困人和挡门可以做功能触发测试，也可以开始收集准确性样本。",
            "低误报性不能只靠一次演示证明，必须用负样本和连续正常运行观察来证明。",
        ],
    )

    doc.add_paragraph("二、架构与代码功能说明", style="Heading 1")
    add_table(doc, ARCHITECTURE_ROWS, widths_cm=[3.0, 7.2, 7.4, 7.4])

    doc.add_paragraph("三、现场测试前置条件", style="Heading 1")
    add_table(doc, MINIMUM_SETUP_ROWS, widths_cm=[4.0, 13.0, 8.0])

    doc.add_paragraph("四、门状态基线测试", style="Heading 1")
    doc.add_paragraph("门状态基线是挡门和困人测试的前置条件。若门缝方差和系统门状态不一致，先调整 ROI 或门方差阈值。")
    add_table(doc, DOOR_BASELINE_ROWS, widths_cm=[3.0, 4.0, 3.0, 3.0, 8.0, 4.0])

    doc.add_paragraph("五、挡门识别测试", style="Heading 1")
    doc.add_paragraph("挡门测试要同时包含正样本和负样本。仅证明能报警，不等于证明低误报。")
    add_table(doc, DOOR_BLOCK_CASE_ROWS, widths_cm=[2.0, 7.0, 4.0, 3.0, 2.8, 4.0, 2.2])

    doc.add_paragraph("六、困人识别测试", style="Heading 1")
    doc.add_paragraph("困人测试必须满足门关闭、轿厢静止、人员在检测区内三个条件；测试时建议临时降低阈值做功能验证，正式观察再恢复现场阈值。")
    add_table(doc, TRAP_CASE_ROWS, widths_cm=[2.0, 7.2, 4.0, 3.0, 2.8, 4.0, 2.0])

    doc.add_paragraph("七、低误报观察记录", style="Heading 1")
    doc.add_paragraph("低误报重点看负样本。负样本包括正常上下客、空轿厢静止、人员短暂停留、光照变化、广告屏变化和网络抖动。")
    add_table(doc, FALSE_POSITIVE_ROWS, widths_cm=[4.0, 2.5, 6.0, 2.2, 2.2, 4.5, 3.6])

    doc.add_paragraph("八、准确性统计口径", style="Heading 1")
    add_table(doc, METRIC_ROWS, widths_cm=[4.0, 4.5, 9.0, 3.5, 4.0])
    add_numbered(
        doc,
        [
            "每条样本先人工标注 expected，再记录系统 predicted。",
            "可从报警记录和证据截图生成 manifest.draft.json，人工复核后再运行统计脚本。",
            "示例命令：python scripts\\validation_summary.py data\\validation\\manifest.example.json --output logs\\validation-summary.json",
            "样本不足、缺少负样本或缺少证据时，统计结果只能作为内部观察值。",
        ],
    )

    doc.add_paragraph("九、最终确认清单", style="Heading 1")
    add_table(doc, FINAL_CHECK_ROWS, widths_cm=[4.0, 13.0, 8.0])

    doc.add_paragraph("十、签字", style="Heading 1")
    add_table(
        doc,
        [
            ["角色", "姓名 / 签字", "日期", "备注"],
            ["现场负责人", "", "", ""],
            ["测试负责人", "", "", ""],
            ["研发负责人", "", "", ""],
            ["项目负责人", "", "", ""],
        ],
        widths_cm=[4.0, 8.0, 5.0, 8.0],
    )


def build_document(site_name: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = create_document("电梯监控系统-现场测试方案与识别验证记录表")
    section = doc.sections[0]
    section.page_width = Cm(29.7)
    section.page_height = Cm(21.0)
    section.left_margin = Cm(1.6)
    section.right_margin = Cm(1.6)
    section.top_margin = Cm(1.4)
    section.bottom_margin = Cm(1.4)
    section.header.paragraphs[0].clear()
    section.footer.paragraphs[0].clear()
    add_cover_page(doc, site_name)
    add_content(doc)
    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate DOCX for field recognition validation.")
    parser.add_argument("--site-name", default="", help="site name shown on the cover page")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    output_path = build_document(args.site_name)
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
