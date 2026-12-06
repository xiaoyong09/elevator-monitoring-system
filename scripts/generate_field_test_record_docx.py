from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from field_docx_common import add_bullets, add_cover, add_table, add_toc_paragraph, create_document


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "doc"
OUTPUT_PATH = OUTPUT_DIR / "电梯监控系统-现场测试问题记录表.docx"

DEFAULT_DELIVERY_DIR = r"E:\电梯监控系统-现场交付包-20260419"


COMMON_ISSUE_CODES = [
    ["问题代码", "说明", "现场重点记录"],
    ["PKG-001", "绿色版在受保护目录需要管理员权限", "安装路径、是否管理员启动、报错截图"],
    ["MON-001", "已连接但无最新画面 / `frame_read_failed`", "RTSP 地址类型、码流、分辨率、last_error、diagnostics"],
    ["MON-002", "启动初期最新画面不可用", "等待时长、刷新诊断前后结果、是否自动恢复"],
    ["MON-003", "摄像机断网后状态更新滞后", "实际断网开始时间、系统变更时间、设备品牌型号"],
    ["AUD-001", "本机有声但摄像机无声", "测试电梯、输出目标、摄像机品牌型号、语音结果截图"],
    ["CFG-001", "重启后配置丢失或开关未保持", "保存时间、重启时间、丢失字段、重现步骤"],
    ["CRASH-001", "运行中崩溃或刷新后崩溃", "最后操作、日志路径、崩溃前页面状态、是否可稳定复现"],
    ["DOOR-001", "门状态与门缝方差不匹配", "门缝方差、门状态、ROI 截图、阈值"],
    ["ALARM-001", "挡门报警未触发或误触发", "门状态、持续时间、ROI、报警截图"],
    ["ALARM-002", "困人报警不触发或误触发", "人员位置、门状态、静止时长、报警截图"],
    ["FLOW-001", "有人活动时误判为电梯运行", "光流阈值、活动画面、运行状态截图"],
]

FUNCTION_ROWS = [
    ["测试项", "结果", "时间", "证据路径 / 备注"],
    ["系统启动（首页、/health、/docs）", "", "", ""],
    ["预检通过（deployment-readiness / run_preflight_check）", "", "", ""],
    ["新增电梯并保存", "", "", ""],
    ["启动监控并获取最新画面", "", "", ""],
    ["抓拍返回当前画面", "", "", ""],
    ["ROI 保存后刷新不丢失", "", "", ""],
    ["自动校准执行并保存结果", "", "", ""],
    ["门状态基线验证", "", "", ""],
    ["挡门测试", "", "", ""],
    ["困人测试", "", "", ""],
    ["语音测试（本机/摄像机/阻断）", "", "", ""],
    ["重启后配置与画面复核", "", "", ""],
]

ISSUE_SUMMARY_ROWS = [
    ["序号", "问题代码", "模块", "严重度", "是否可复现", "当前状态", "责任人 / 备注"],
    ["1", "", "", "", "", "", ""],
    ["2", "", "", "", "", "", ""],
    ["3", "", "", "", "", "", ""],
    ["4", "", "", "", "", "", ""],
    ["5", "", "", "", "", "", ""],
]


def add_issue_detail_block(doc, index: int) -> None:
    doc.add_paragraph(f"问题明细 {index}", style="Heading 2")
    add_table(
        doc,
        [
            ["字段", "填写内容"],
            ["问题代码 / 标题", ""],
            ["电梯编号 / 摄像机品牌型号", ""],
            ["触发时间 / 测试人员", ""],
            ["触发步骤", ""],
            ["期望结果", ""],
            ["实际结果", ""],
            ["是否稳定复现", ""],
            ["相关参数", "如 RTSP 地址类型、主/子码流、分辨率、门缝方差、光流阈值等"],
            ["diagnostics / `last_error`", ""],
            ["证据路径", "截图、录屏、日志、抓拍、导出 JSON 路径"],
            ["临时绕行方案", ""],
            ["复测结果", ""],
        ],
        widths_cm=[4.5, 11.3],
        header_center=True,
    )


def add_cover_page(doc, delivery_dir: str) -> None:
    add_cover(
        doc,
        title_lines=["电梯监控系统", "现场测试问题记录表"],
        subtitle_lines=[
            "用途：指导现场工程人员边测边记录问题、证据和复测结论",
            f"生成日期：{datetime.now():%Y-%m-%d %H:%M}",
            f"建议归档目录：{delivery_dir or '待复制到目标盘'}",
        ],
        info_rows=[
            ["项目", "说明"],
            ["填写原则", "每个问题都要写“现象 + 触发步骤 + 证据路径 + 复测结果”，不要只写一句口头描述"],
            ["适用场景", "安装版、绿色版、单电梯联调、多品牌摄像机兼容性测试"],
            ["重点目标", "帮助研发快速复现问题，减少重复返场和重复沟通"],
            ["配套文档", "请与《现场部署安装测试说明书》一起发给现场工程人员"],
        ],
        reminder="遇到异常先截图、导出 diagnostics、记录时间，再做刷新、重启或换参数。",
    )


def add_content(doc) -> None:
    doc.add_paragraph("目录", style="Heading 1")
    add_toc_paragraph(doc.add_paragraph())

    doc.add_paragraph("一、基本信息", style="Heading 1")
    add_table(
        doc,
        [
            ["字段", "填写内容", "字段", "填写内容"],
            ["项目名称", "", "测试日期", ""],
            ["现场名称", "", "测试人员", ""],
            ["联系电话", "", "部署方式", "安装版 / 绿色版"],
            ["安装路径", "", "是否管理员运行", "是 / 否"],
            ["操作系统", "", "主机名", ""],
            ["现场网络", "有线 / 无线 / VPN / 其他", "是否关闭息屏睡眠", "是 / 否"],
        ],
        widths_cm=[2.8, 5.0, 3.0, 5.1],
    )

    doc.add_paragraph("二、摄像机与电梯信息", style="Heading 1")
    add_table(
        doc,
        [
            ["电梯编号", "摄像机品牌", "型号", "IP / 网络方式", "RTSP 地址类型", "语音预期"],
            ["", "", "", "", "", ""],
            ["", "", "", "", "", ""],
            ["", "", "", "", "", ""],
        ],
        widths_cm=[2.0, 2.4, 3.6, 2.8, 3.0, 2.7],
    )

    doc.add_paragraph("三、进场前检查", style="Heading 1")
    add_bullets(
        doc,
        [
            "绿色版已完整解压，且不在 C 盘根目录或 Program Files 下运行。",
            "VLC 或厂家工具已验证目标 RTSP 地址可播放。",
            "已记录品牌、型号、主码流/子码流、分辨率和是否无线网络。",
            "系统首页、`/health`、`/docs`、预检接口均可访问。",
            "已关闭自动息屏、睡眠、锁屏，并确认允许保存截图和日志。",
        ],
    )

    doc.add_paragraph("四、常见问题代码参考", style="Heading 1")
    doc.add_paragraph("建议现场填写时优先引用以下问题代码，便于后续研发归类和复测。")
    add_table(doc, COMMON_ISSUE_CODES, widths_cm=[2.3, 4.8, 8.2])

    doc.add_paragraph("五、功能测试记录", style="Heading 1")
    doc.add_paragraph("每做完一项就填一项，不要等全部测完再回忆。")
    add_table(doc, FUNCTION_ROWS, widths_cm=[5.3, 2.0, 2.0, 6.0])

    doc.add_paragraph("六、问题摘要", style="Heading 1")
    doc.add_paragraph("如果同一问题多次出现，只保留一个主问题编号，并在备注中记录不同复现时间。")
    add_table(doc, ISSUE_SUMMARY_ROWS, widths_cm=[1.1, 2.0, 2.2, 1.6, 1.8, 2.0, 6.0])

    doc.add_paragraph("七、问题详细记录", style="Heading 1")
    add_issue_detail_block(doc, 1)
    add_issue_detail_block(doc, 2)
    add_issue_detail_block(doc, 3)

    doc.add_paragraph("八、现场结论", style="Heading 1")
    add_table(
        doc,
        [
            ["结论项", "填写内容"],
            ["本次是否达到“继续联调”条件", "是 / 否"],
            ["本次是否达到“可试点部署”条件", "是 / 否"],
            ["本次是否完成“一台电梯最小成功闭环”", "是 / 否"],
            ["仍需优先整改的问题", ""],
            ["下轮现场测试建议", ""],
            ["研发需重点复现的问题", ""],
        ],
        widths_cm=[5.1, 10.7],
    )

    doc.add_paragraph("签字区", style="Heading 2")
    add_table(
        doc,
        [
            ["角色", "签字"],
            ["测试负责人", ""],
            ["现场负责人", ""],
            ["项目负责人", ""],
        ],
        widths_cm=[4.0, 11.8],
    )


def build_document(delivery_dir: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = create_document("电梯监控系统-现场测试问题记录表")
    add_cover_page(doc, delivery_dir)
    add_content(doc)
    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate the field issue record DOCX form.")
    parser.add_argument("--delivery-dir", default=DEFAULT_DELIVERY_DIR, help="final delivery directory shown inside the document")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    output_path = build_document(args.delivery_dir)
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
