from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm

from field_docx_common import add_bullets, add_cover, add_numbered, add_table, add_toc_paragraph, create_document


ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
OUTPUT_DIR = ROOT / "output" / "doc"
OUTPUT_PATH = OUTPUT_DIR / "电梯监控系统-现场部署安装测试说明书.docx"
ISSUE_FORM_OUTPUT_PATH = OUTPUT_DIR / "电梯监控系统-现场测试问题记录表.docx"
PLAYWRIGHT_DIR = ROOT / "output" / "playwright"

DEFAULT_DELIVERY_DIR = r"E:\电梯监控系统-现场交付包-20260419"


HIGH_RISK_ROWS = [
    ["问题类别", "现场表现", "高概率原因", "建议预防动作"],
    [
        "绿色版启动",
        "绿色版放在 C 盘受保护目录时需要管理员权限才能运行",
        "目录不可写或被系统策略拦截",
        "绿色版优先解压到桌面、D 盘或非系统目录；不要放到 C 盘根目录或 Program Files",
    ],
    [
        "视频首帧",
        "显示已连接但最新画面不可用，刷新诊断后恢复",
        "监控线程刚启动，首帧还未稳定",
        "启动监控后先等待 3 到 5 秒再点刷新诊断，首次测试不要连续快速点击",
    ],
    [
        "离线判断",
        "摄像机断网后系统仍显示在线一段时间",
        "设备端 TCP 会话未立即断开，离线依赖下一轮读帧失败或超时",
        "断网测试至少持续 2 分钟，并同步记录 diagnostics、最后帧时间和现场实际断网时间",
    ],
    [
        "读帧失败",
        "已连接但无法读取视频帧，偶发 `frame_read_failed`",
        "主码流过大、分辨率过高、网络抖动或设备兼容性差",
        "优先改子码流或 720P；先用 VLC/厂家工具验证 RTSP，再进系统联调",
    ],
    [
        "萤石接入",
        "萤石云品牌地址失败，但海康兼容 RTSP 地址可用",
        "当前现场设备更适合走海康兼容局域网路径",
        "CS-H4-V201-1H3WKFL 优先使用局域网海康兼容 RTSP 地址做视频和语音验证",
    ],
    [
        "刷新诊断崩溃",
        "画面延迟或高帧率异常时，点刷新诊断后容易崩溃",
        "不稳定码流叠加前端刷新、抓拍和状态查询",
        "先确认画面稳定后再做刷新诊断；异常流只保留一次取证，不要连续点刷新",
    ],
    [
        "参数持久化",
        "重启后公众号、语音开关、部分参数需要重新填写",
        "现场没有验证“保存后重启再读回”闭环",
        "每次完成配置后必须重启一次，验证配置是否仍存在再继续下一项测试",
    ],
    [
        "语音预期",
        "本机有声音，但摄像机没有声音",
        "摄像机外放链路与本机扬声器链路不是一回事",
        "设置页选择电梯后再测试语音，并按厂商分流结果记录“本机播放/摄像机外放/阻断原因”",
    ],
    [
        "门状态与报警",
        "门缝方差、门状态、挡门/困人判断不匹配",
        "ROI 重叠、阈值不合适、人员检测区压到门缝区",
        "先做 ROI 和门状态基线，再测挡门，再测困人；每一步都要留截图和参数值",
    ],
    [
        "运行状态误判",
        "有人活动时系统判定电梯在运行",
        "光流阈值过低，人员动作被当成轿厢运动",
        "先在无人场景记录静止基线，再调光流阈值；建议现场复测 3 次后再确认阈值",
    ],
]

CAMERA_ROWS = [
    ["摄像机", "视频接入建议", "语音能力预期", "本轮现场建议"],
    [
        "海康威视 K32HV2-LT 4MM",
        "优先使用局域网 RTSP，主码流不稳时切子码流或 720P",
        "已接入海康本地对讲链路，可作为首选摄像机外放验证对象",
        "优先拿它完成“一台电梯成功闭环”验证",
    ],
    [
        "萤石云 CS-H4-V201-1H3WKFL",
        "优先使用海康兼容局域网 RTSP 地址，不建议先走云平台路径",
        "若走海康兼容局域网链路，可复用海康语音外放；若只走云平台则当前版本仍受限",
        "先验证视频和外放链路类型，再决定是否做摄像机外放测试",
    ],
    [
        "大华 DH-P20A2-W",
        "先保证视频联调稳定，再做离线测试；断网状态可能延迟反映",
        "当前型号仍需 NVR 或 NetSDK 对讲链路，不应承诺摄像机直接外放成功",
        "本轮把它作为视频、掉线、稳定性验证对象，不作为首个外放成功样本",
    ],
]

SUCCESS_PATH = [
    "先只接入 1 台电梯，不要首轮就同时测多台电梯和多种报警。",
    "首选海康摄像机完成视频接入、抓拍、ROI 保存、自动校准和语音测试。",
    "挡门测试放在困人测试之前，先确认门状态与门缝方差匹配，再测挡门时长触发。",
    "困人测试必须在门关闭、轿厢静止、人员检测区不压住门缝区的前提下进行。",
    "做完一次完整闭环后，再换萤石或大华补充兼容性验证，避免一次性把问题混在一起。",
]

PRECHECK_ITEMS = [
    "绿色版必须先完整解压，且解压到桌面、D 盘或其他可写目录。",
    "安装版和绿色版都要确认浏览器可打开 `http://127.0.0.1:8000`、`/health`、`/docs`。",
    "联调前关闭 Windows 自动息屏、睡眠、锁屏和自动休眠网卡策略。",
    "每个摄像机先用 VLC 或厂家工具单独验证 RTSP 再进系统。",
    "记录摄像机品牌、型号、IP、RTSP 地址类型、码流类型、分辨率、是否无线网络。",
    "测试前确认现场允许保存日志、抓拍、截图和问题单。",
]

TEST_SEQUENCE_ROWS = [
    ["步骤", "要做什么", "通过标准", "必须留存"],
    [
        "1",
        "基础启动与预检",
        "首页、`/health`、`/docs`、`deployment-readiness` 可访问，且无 FAIL 阻塞项",
        "健康检查截图、预检 JSON",
    ],
    [
        "2",
        "新增 1 台测试电梯并保存",
        "列表、详情、参数配置页均可打开，保存后刷新仍在",
        "电梯列表截图",
    ],
    [
        "3",
        "启动监控并等待首帧",
        "最新画面可用；若刚启动不可用，3 到 5 秒后刷新诊断能恢复",
        "详情页截图、diagnostics",
    ],
    [
        "4",
        "抓拍与刷新诊断",
        "`/snapshot` 返回当前画面，刷新诊断不崩溃",
        "抓拍 JPG、diagnostics 文本",
    ],
    [
        "5",
        "ROI 标定与保存",
        "门缝区、屏蔽区、人员检测区保存后刷新不丢失",
        "ROI 截图",
    ],
    [
        "6",
        "自动校准",
        "校准成功并能看到/读回校准后的参数；失败时不手工覆盖全部参数",
        "校准前后截图、失败信息",
    ],
    [
        "7",
        "门状态基线验证",
        "关门、开门、半开门时门缝方差与门状态基本匹配",
        "三种状态截图与参数值",
    ],
    [
        "8",
        "挡门测试",
        "门开启状态下，人员或物体持续进入门缝区后能按阈值触发提示/报警",
        "报警截图、门状态截图、问题单",
    ],
    [
        "9",
        "困人测试",
        "门关闭、轿厢静止、人员静止满足阈值后触发；报警截图中应能看见人",
        "报警截图、diagnostics、问题单",
    ],
    [
        "10",
        "语音测试",
        "必须记录输出目标是本机扬声器还是摄像机扬声器；大华阻断也要记录",
        "设置页结果截图、现场录音/视频",
    ],
    [
        "11",
        "重启后复核",
        "重启系统后配置、参数、开关和监控画面状态符合预期",
        "重启后截图、问题单",
    ],
]


def add_screenshot(doc, title: str, image_path: Path, width_cm: float = 15.8) -> None:
    doc.add_paragraph(title, style="Heading 3")
    if image_path.exists():
        doc.add_picture(str(image_path), width=Cm(width_cm))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption = doc.add_paragraph(f"图：{title}")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        doc.add_paragraph(f"截图缺失：{image_path.name}")


def format_file_size(path: Path) -> str:
    if not path.exists():
        return "待生成"
    if path.is_dir():
        return "目录"
    size_mb = path.stat().st_size / (1024 * 1024)
    return f"{size_mb:.2f} MB"


def format_timestamp(path: Path) -> str:
    if not path.exists():
        return "待生成"
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


def describe_artifact(path: Path) -> str:
    if not path.exists():
        return f"未生成（预期路径：{path}）"
    return f"{path.name} | {format_file_size(path)} | {format_timestamp(path)}"


def build_delivery_rows(delivery_dir: str) -> list[list[str]]:
    setup_exe = DIST_DIR / "ElevatorMonitor-win-x64-setup.exe"
    portable_zip = DIST_DIR / "ElevatorMonitor-win-x64-portable.zip"
    portable_dir = DIST_DIR / "ElevatorMonitor"

    return [
        ["交付件", "用途", "当前状态"],
        ["安装包版 EXE", "适合正式装机、桌面快捷方式和长期驻场使用", describe_artifact(setup_exe)],
        ["绿色版 ZIP", "适合不会安装、临时试跑或现场快速替换", describe_artifact(portable_zip)],
        ["绿色版目录", "可直接拷贝到 U 盘或现场电脑运行", describe_artifact(portable_dir)],
        ["现场部署说明书", "指导安装、测试顺序、问题预防和取证回传", describe_artifact(OUTPUT_PATH)],
        ["现场问题记录表", "指导现场工程师逐项记录问题、证据和复测结论", describe_artifact(ISSUE_FORM_OUTPUT_PATH)],
        ["建议交付目录", "推荐最终发给现场工程人员的归档位置", delivery_dir or "生成后复制到目标盘/共享目录"],
    ]


def add_cover_page(doc, delivery_dir: str) -> None:
    add_cover(
        doc,
        title_lines=["电梯监控系统", "现场部署安装测试说明书"],
        subtitle_lines=[
            "适用版本：安装包版 + 绿色版",
            f"生成日期：{datetime.now():%Y-%m-%d %H:%M}",
            "适用对象：现场工程人员、实施人员、联调测试人员",
            f"建议归档目录：{delivery_dir or '待复制到目标盘'}",
        ],
        info_rows=[
            ["项目", "说明"],
            ["本轮目标", "减少重复返场，提升下一轮现场测试首轮成功率，并确保问题能被精准留档"],
            ["成功目标", "至少先完成 1 台电梯的视频接入、抓拍、ROI 保存、自动校准、挡门或困人场景中的 1 个闭环"],
            ["核心提醒", "先做稳定性和参数基线，再做报警和语音；不要把本机播报与摄像机外放混为一谈"],
            ["配套文档", "请同时发放《现场测试问题记录表》，现场必须边测边填"],
        ],
        reminder="先在现场把问题记录清楚，再谈结论；没有证据的“通过/失败”都不利于后续整改。",
    )


def add_content(doc, delivery_dir: str) -> None:
    doc.add_paragraph("目录", style="Heading 1")
    add_toc_paragraph(doc.add_paragraph())

    doc.add_paragraph("一、交付件清单", style="Heading 1")
    doc.add_paragraph(
        "本次交付包含安装包版、绿色版、现场部署安装测试说明书以及现场测试问题记录表。"
        "现场工程师建议先读说明书，再按其中的顺序做联调，并同步填写问题记录表。"
    )
    add_table(doc, build_delivery_rows(delivery_dir), widths_cm=[3.5, 5.6, 6.7])

    doc.add_paragraph("二、现场高概率问题分析", style="Heading 1")
    doc.add_paragraph(
        "以下问题是根据近期现场反馈整理出的高概率复发项。下一轮现场测试不要只关注“是否出问题”，"
        "更要关注“是否提前规避、是否留下足够证据、是否完成复测闭环”。"
    )
    add_table(doc, HIGH_RISK_ROWS, widths_cm=[2.4, 3.8, 4.8, 5.0])

    doc.add_paragraph("三、三种现场摄像机的推荐使用方式", style="Heading 1")
    doc.add_paragraph(
        "本轮建议不要三种摄像机同时作为首个成功样本。先用最容易打通的一种完成完整闭环，再逐个补充兼容性验证。"
    )
    add_table(doc, CAMERA_ROWS, widths_cm=[3.5, 4.5, 4.1, 4.0])

    doc.add_paragraph("四、进场前必须完成的准备", style="Heading 1")
    add_bullets(doc, PRECHECK_ITEMS)

    doc.add_paragraph("五、推荐的首轮成功路径", style="Heading 1")
    doc.add_paragraph(
        "如果目标是“明天现场先成功一台电梯”，建议按下面的路径做。该路径的核心是先控制变量，把视频链路、参数基线、报警触发和语音链路拆开验证。"
    )
    add_numbered(doc, SUCCESS_PATH)

    doc.add_paragraph("六、现场测试顺序与留档要求", style="Heading 1")
    doc.add_paragraph("建议严格按顺序执行，每一步不通过就先记录问题、留证据，再决定是否继续。")
    add_table(doc, TEST_SEQUENCE_ROWS, widths_cm=[1.1, 4.2, 6.0, 5.2])

    doc.add_paragraph("七、出现异常时的处理原则", style="Heading 1")
    add_bullets(
        doc,
        [
            "任何“刷新诊断、切码流、重启监控、重启系统”动作前，先保留现象截图、时间点和 diagnostics。",
            "萤石画面高延迟或偶发 `frame_read_failed` 时，不要反复点击“刷新诊断”；先保留一次证据，再做一次调整复测。",
            "大华掉线测试不要以 10 到 20 秒为准，应至少保持 2 分钟，并记录断网开始时间和系统显示时间差。",
            "公众号配置必须测试“保存后重启系统再读回”；只测当前页面填写成功没有意义。",
            "门状态、挡门、困人相关问题不能只看结论，必须把 ROI、阈值、门缝方差、画面截图一起留档。",
            "如果系统崩溃，先记录崩溃前最后一次操作、画面状态、日志位置，再重启；不要直接口头描述“容易崩溃”。",
        ],
    )

    doc.add_paragraph("八、现场必须回传的资料", style="Heading 1")
    add_bullets(
        doc,
        [
            "《现场测试问题记录表》原件或拍照版，且每个问题至少包含现象、重现步骤、证据路径和复测结论。",
            "首页、监控大屏、电梯详情页、参数配置页、设置页语音结果页至少各 1 张截图。",
            "`logs\\deployment-preflight.json` 和 `logs\\pilot-live-report.json`。",
            "抓拍 JPG、报警截图或失败原因截图。",
            "diagnostics 文本或导出结果，至少覆盖所有失败项。",
            "若做了重启验证，需包含重启前后配置对比结果。",
        ],
    )

    doc.add_paragraph("九、一台电梯最小成功判定", style="Heading 1")
    add_bullets(
        doc,
        [
            "系统可正常启动，`/health`、`/docs`、预检接口可访问。",
            "至少 1 路真实 RTSP 稳定接入，最新画面可用，抓拍可返回。",
            "门缝区、屏蔽区、人员检测区已保存且刷新不丢失。",
            "自动校准至少执行 1 次，并能确认结果是否保存。",
            "挡门或困人场景至少有 1 个能够被正确验证，且证据截图与结论一致。",
            "语音测试已明确区分本机播放、摄像机外放或阻断原因。",
            "重启后至少验证 1 次配置持久化和监控恢复情况。",
        ],
    )

    doc.add_paragraph("十、建议交付目录结构", style="Heading 1")
    doc.add_paragraph(
        "建议最终对外发送给现场工程人员的目录至少包含安装包版 EXE、绿色版 ZIP、解压后的绿色版目录、现场说明书和问题记录表。"
    )
    structure = doc.add_paragraph()
    structure.add_run(
        f"{delivery_dir or 'E:\\电梯监控系统-现场交付包-日期'}\n"
        "├─ 00-交付清单.txt\n"
        "├─ 01-文档\\电梯监控系统-现场部署安装测试说明书.docx\n"
        "├─ 01-文档\\电梯监控系统-现场测试问题记录表.docx\n"
        "├─ 02-安装包版\\ElevatorMonitor-win-x64-setup.exe\n"
        "├─ 03-绿色版压缩包\\ElevatorMonitor-win-x64-portable.zip\n"
        "└─ 04-绿色版目录\\ElevatorMonitor\\..."
    )

    doc.add_paragraph("十一、界面参考截图", style="Heading 1")
    add_screenshot(doc, "安装后首页示意", PLAYWRIGHT_DIR / "installed-home.png")
    add_screenshot(doc, "监控大屏示意", PLAYWRIGHT_DIR / "home-viewport.png")
    add_screenshot(doc, "电梯管理页面示意", PLAYWRIGHT_DIR / "elevators-viewport.png")


def build_document(delivery_dir: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = create_document("电梯监控系统-现场部署安装测试说明书")
    add_cover_page(doc, delivery_dir)
    add_content(doc, delivery_dir)
    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate the field deployment and testing DOCX guide.")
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
