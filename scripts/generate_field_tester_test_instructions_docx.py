from __future__ import annotations

from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENTATION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "doc"
OUTPUT_PATH = OUTPUT_DIR / "电梯监控系统-现场测试人员测试说明.docx"

FONT_NAME = "Microsoft YaHei"
ACCENT = "1F4E79"
ACCENT_DARK = "173B63"
LIGHT_BLUE = "EAF2FB"
LIGHT_GRAY = "F5F7FA"
WARNING = "FFF2CC"


def set_east_asia_font(run, name: str = FONT_NAME) -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)


def set_document_layout(doc: Document) -> None:
    section = doc.sections[0]
    section.orientation = WD_ORIENTATION.LANDSCAPE
    section.page_width = Cm(29.7)
    section.page_height = Cm(21.0)
    section.left_margin = Cm(1.5)
    section.right_margin = Cm(1.5)
    section.top_margin = Cm(1.3)
    section.bottom_margin = Cm(1.2)

    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    normal.font.size = Pt(9.5)

    for style_name, size, color in [
        ("Title", 23, ACCENT_DARK),
        ("Heading 1", 15, ACCENT_DARK),
        ("Heading 2", 11.5, ACCENT),
        ("Heading 3", 10.5, ACCENT),
    ]:
        style = doc.styles[style_name]
        style.font.name = FONT_NAME
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header.add_run("电梯监控系统 | 现场测试人员测试说明")
    set_east_asia_font(header_run)
    header_run.font.size = Pt(8.5)
    header_run.font.color.rgb = RGBColor.from_string("667085")

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_run = footer.add_run("辅助预警试运行资料，现场结论以人工复核和证据留存为准")
    set_east_asia_font(footer_run)
    footer_run.font.size = Pt(8)
    footer_run.font.color.rgb = RGBColor.from_string("667085")


def shade_cell(cell, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), color)


def set_cell_margins(cell, top: int = 80, start: int = 100, bottom: int = 80, end: int = 100) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin_name, value in {"top": top, "start": start, "bottom": bottom, "end": end}.items():
        node = tc_mar.find(qn(f"w:{margin_name}"))
        if node is None:
            node = OxmlElement(f"w:{margin_name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_cm: float) -> None:
    cell.width = Cm(width_cm)
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(int(width_cm * 567)))
    tc_w.set(qn("w:type"), "dxa")


def set_cell_text(
    cell,
    text: str,
    *,
    bold: bool = False,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
    size: float = 9,
    color: str = "101828",
) -> None:
    cell.text = ""
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    set_cell_margins(cell)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.08
    for index, line in enumerate(text.split("\n")):
        if index:
            paragraph.add_run().add_break()
        run = paragraph.add_run(line)
        set_east_asia_font(run)
        run.bold = bold
        run.font.size = Pt(size)
        run.font.color.rgb = RGBColor.from_string(color)


def add_table(
    doc: Document,
    rows: list[list[str]],
    widths_cm: list[float],
    *,
    header_fill: str = LIGHT_BLUE,
    font_size: float = 8.8,
):
    table = doc.add_table(rows=1, cols=len(rows[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    header_cells = table.rows[0].cells
    for column_index, value in enumerate(rows[0]):
        set_cell_width(header_cells[column_index], widths_cm[column_index])
        shade_cell(header_cells[column_index], header_fill)
        set_cell_text(
            header_cells[column_index],
            value,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            size=font_size,
            color=ACCENT_DARK,
        )

    for row_index, row in enumerate(rows[1:], start=1):
        cells = table.add_row().cells
        for column_index, value in enumerate(row):
            set_cell_width(cells[column_index], widths_cm[column_index])
            if row_index % 2 == 0:
                shade_cell(cells[column_index], "FBFCFE")
            align = WD_ALIGN_PARAGRAPH.CENTER if column_index in (0, len(row) - 1) else WD_ALIGN_PARAGRAPH.LEFT
            set_cell_text(cells[column_index], value, align=align, size=font_size)

    doc.add_paragraph()
    return table


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(text, style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.space_before = Pt(5 if level == 1 else 3)
    paragraph.paragraph_format.space_after = Pt(3)


def add_note(doc: Document, title: str, body: str, *, fill: str = WARNING) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    cell = table.rows[0].cells[0]
    set_cell_width(cell, 26.0)
    shade_cell(cell, fill)
    set_cell_text(cell, f"{title}\n{body}", bold=False, size=9.2, color="101828")
    first_run = cell.paragraphs[0].runs[0]
    first_run.bold = True
    first_run.font.color.rgb = RGBColor.from_string(ACCENT_DARK)
    doc.add_paragraph()


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(1)
        run = paragraph.add_run(item)
        set_east_asia_font(run)
        run.font.size = Pt(9.2)


def add_numbered(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(1)
        run = paragraph.add_run(item)
        set_east_asia_font(run)
        run.font.size = Pt(9.2)


def add_cover(doc: Document) -> None:
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(16)
    run = title.add_run("电梯监控系统\n现场测试人员测试说明")
    set_east_asia_font(run)
    run.font.size = Pt(25)
    run.font.bold = True
    run.font.color.rgb = RGBColor.from_string(ACCENT_DARK)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(10)
    for line in [
        "适用范围：安装启动、摄像机接入、ROI标定、困人识别、挡门识别、低误报观察",
        f"生成时间：{datetime.now():%Y-%m-%d %H:%M}",
        "版本说明：包含 ROI 运行中热更新、ROI健康诊断、困人报警待处理去重、异常码流暂停识别等修复后的测试要求",
    ]:
        r = subtitle.add_run(line + "\n")
        set_east_asia_font(r)
        r.font.size = Pt(11)
        r.font.color.rgb = RGBColor.from_string("344054")

    add_table(
        doc,
        [
            ["交付对象", "现场工程师、测试人员、项目实施人员"],
            ["核心目标", "确认安装包可启动，确认真实摄像机可稳定接入，确认 ROI 不丢失，按同一口径收集困人和挡门识别样本。"],
            ["重要边界", "当前版本可进入现场试运行和样本采集；准确率、低误报率必须基于正负样本和人工复核后再下结论。"],
            ["证据要求", "每个异常和每次报警都要保留时间、截图、报警记录、diagnostics、现场人工结论。"],
        ],
        widths_cm=[4.0, 18.0],
        font_size=9.5,
    )
    add_note(
        doc,
        "现场安全提醒",
        "本系统当前定位为辅助预警和联调验证工具，不替代物业、电梯维保和现场人员既有应急流程。任何困人、挡门或异常情况均以现场安全处置优先。",
    )
    doc.add_page_break()


def add_version_focus(doc: Document) -> None:
    add_heading(doc, "一、本次打包版重点验证内容")
    add_table(
        doc,
        [
            ["修复/能力", "现场要验证什么", "通过判断"],
            [
                "ROI运行中热更新",
                "监控已经启动时，重新绘制门缝ROI、人员检测ROI或屏蔽区后保存，不重启系统直接刷新详情页和诊断。",
                "画面恢复后 ROI 仍显示正确，报警逻辑使用新 ROI，重启后仍可读回。",
            ],
            [
                "ROI健康诊断",
                "在详情页或诊断结果中查看 roi_health，重点看 missing、out_of_frame、stale_frame_shape 等状态。",
                "ROI缺失或超出画面时能被提示；正常 ROI 不应报异常。",
            ],
            [
                "困人报警去重",
                "同一电梯已有待处理困人报警时，持续满足困人条件一段时间。",
                "不重复堆积多个待处理困人报警；处理完成后新的有效事件可以再次生成。",
            ],
            [
                "异常码流暂停识别",
                "断网、卡流、画面冻结、重连期间观察报警。",
                "stream_state 为 reconnecting、stale、error、waiting_for_frame 或 frozen_suspected 时不应新增困人/挡门误报。",
            ],
        ],
        widths_cm=[4.2, 13.2, 8.5],
    )

    add_note(
        doc,
        "关于 ROI 看不到的问题",
        "如果再次出现 ROI 突然不可见，先不要直接重启覆盖现场。请截图、导出 diagnostics、记录摄像机分辨率和 ROI 坐标，再尝试刷新详情页、重新保存 ROI、重启监控。这样才能判断是画面尺寸变化、码流未出首帧、旧配置未热更新，还是前端显示问题。",
        fill="EAF2FB",
    )


def add_installation(doc: Document) -> None:
    add_heading(doc, "二、安装包和绿色包使用步骤")
    add_table(
        doc,
        [
            ["方式", "适用场景", "操作步骤", "必须确认"],
            [
                "安装包 EXE",
                "现场长期驻机、需要桌面快捷方式",
                "运行 ElevatorMonitor-win-x64-setup.exe，按提示选择安装目录，安装完成后从桌面或开始菜单启动。",
                "浏览器可打开 http://127.0.0.1:8000，/health 返回 ok。",
            ],
            [
                "绿色包 ZIP",
                "临时试跑、U盘交付、无需写入系统安装项",
                "解压 ElevatorMonitor-win-x64-portable.zip 到桌面、D盘或其他可写目录，运行 START_PORTABLE.bat 或 ElevatorMonitor.exe。",
                "不要直接在压缩包内运行；运行目录下能生成 logs、data 等文件。",
            ],
        ],
        widths_cm=[3.0, 5.0, 11.0, 7.0],
    )
    add_numbered(
        doc,
        [
            "启动后等待 5 到 10 秒，再打开浏览器访问 http://127.0.0.1:8000。",
            "访问 http://127.0.0.1:8000/health，确认返回服务健康信息。",
            "访问 http://127.0.0.1:8000/docs，确认接口文档可打开，便于现场导出诊断。",
            "测试期间不要让 Windows 自动睡眠、锁屏或关闭网卡省电。",
            "每次换版本前，先备份旧版本目录中的 data、logs 和现场截图。",
        ]
    )


def add_camera_and_roi(doc: Document) -> None:
    add_heading(doc, "三、摄像机接入和 ROI 标定")
    add_table(
        doc,
        [
            ["项目", "推荐要求", "不满足时的风险"],
            ["视频编码", "优先 H.264，关闭 H.264+、H.265、智能编码；优先子码流或 720P。", "OpenCV/FFmpeg 可能读帧失败、花屏、延迟大或频繁重连。"],
            ["帧率/码率", "10 到 15fps，码率先控制在 1 到 2Mbps，联调稳定后再调整。", "码流过大容易出现 frame_read_failed、stale 或冻结误判。"],
            ["RTSP验证", "先用 VLC 或厂家工具连续播放 30 分钟，再接入系统。", "系统问题和摄像机链路问题会混在一起，难以定位。"],
            ["网络", "优先有线局域网，摄像机、电脑和网关地址清楚记录。", "无线弱信号会导致画面冻结、延迟和误报风险上升。"],
        ],
        widths_cm=[3.2, 12.3, 10.3],
    )
    add_table(
        doc,
        [
            ["ROI类型", "绘制位置", "注意事项", "现场记录"],
            ["门缝ROI", "覆盖电梯门缝变化最明显区域。", "不要压到广告屏、强反光、乘客身体高频活动区域。", ""],
            ["人员检测ROI", "覆盖轿厢内可能有人停留的位置。", "不要过度覆盖门缝ROI；不要只画很小一块地面。", ""],
            ["屏蔽区/遮罩", "广告屏、楼层屏、强反光、固定闪烁区域。", "用于降低误报，不要遮掉主要人体区域。", ""],
            ["楼层显示ROI", "有楼层屏且清晰时再画。", "只作为辅助运行状态依据，先保证门状态和人员检测稳定。", ""],
        ],
        widths_cm=[3.2, 7.5, 9.8, 5.3],
    )
    add_note(
        doc,
        "ROI 保存后的确认动作",
        "保存 ROI 后，现场人员必须刷新详情页，查看最新画面中 ROI 是否可见，并记录 diagnostics 中 roi_health。现在保存配置后会尝试运行中生效，但现场仍要做一次“保存后不重启”和“重启后读回”的双确认。",
    )


def add_diagnostics(doc: Document) -> None:
    add_heading(doc, "四、诊断项怎么读")
    add_table(
        doc,
        [
            ["诊断项", "正常表现", "异常时怎么处理"],
            ["latest_frame_available", "true，且截图能看到当前画面。", "false 时先不要测识别，记录 last_error 和 stream_state，检查 RTSP。"],
            ["stream_state", "connected 或正常读帧状态。", "reconnecting、stale、error、waiting_for_frame 时先处理码流，不评价识别准确率。"],
            ["frozen_frame_suspected", "false。", "true 时说明画面疑似冻结，此时系统应暂停新增识别报警，需检查网络和码流。"],
            ["last_error", "为空或仅有历史短暂错误。", "出现 bytestream、frame_read_failed、timeout 时，先降码率或切子码流。"],
            ["reconnect_attempts", "稳定运行时不持续增加。", "持续增加说明链路不稳定，先做摄像机和网络排查。"],
            ["roi_health", "各 ROI present、in_frame、frame_shape 匹配。", "missing 或 out_of_frame 时重新标定 ROI，并记录当时画面尺寸。"],
        ],
        widths_cm=[5.0, 9.8, 11.0],
    )


def add_recognition_tests(doc: Document) -> None:
    add_heading(doc, "五、挡门识别测试")
    add_table(
        doc,
        [
            ["编号", "场景", "期望结果", "系统结果", "证据路径", "结论"],
            ["DB-P1", "门打开后人员或物体持续挡住门缝超过阈值。", "生成挡门报警或提示。", "", "", ""],
            ["DB-N1", "正常上下客，门在阈值内关闭。", "不报警。", "", "", ""],
            ["DB-N2", "门开但无人挡门，广告屏或光照变化。", "不报警。", "", "", ""],
            ["DB-N3", "关门状态下轿厢内有人活动。", "不触发挡门。", "", "", ""],
        ],
        widths_cm=[2.0, 8.4, 5.2, 3.3, 5.0, 2.0],
    )
    doc.add_page_break()
    add_heading(doc, "六、困人识别测试")
    add_table(
        doc,
        [
            ["编号", "场景", "期望结果", "系统结果", "证据路径", "结论"],
            ["TR-P1", "门关闭，轿厢静止，人员在检测区内持续超过困人阈值。", "生成困人报警。", "", "", ""],
            ["TR-P2", "门关闭，人员动作较少但未离开检测区。", "进入疑似并最终报警。", "", "", ""],
            ["TR-N1", "门关闭后电梯正常运行，有楼层变化或明显运行光流。", "不触发困人。", "", "", ""],
            ["TR-N2", "门关闭，空轿厢静止超过阈值。", "不触发困人。", "", "", ""],
            ["TR-N3", "门打开或正在上下客。", "不触发困人。", "", "", ""],
        ],
        widths_cm=[2.0, 8.4, 5.2, 3.3, 5.0, 2.0],
    )
    add_note(
        doc,
        "困人测试前提",
        "困人测试只在门已关闭、轿厢静止、人员位于人员检测 ROI 内时评价。码流异常、ROI异常、门状态基线错误时，不要把结果计入准确率统计。",
        fill="EAF2FB",
    )


def add_accuracy_section(doc: Document) -> None:
    add_heading(doc, "七、准确性和低误报观察口径")
    add_table(
        doc,
        [
            ["指标", "计算方式", "现场最低记录要求", "本轮结果"],
            ["召回率 recall", "TP / (TP + FN)", "每类正样本至少 5 次起步，后续建议累计 30 次以上。", ""],
            ["精确率 precision", "TP / (TP + FP)", "必须记录误报样本，否则不能评价低误报。", ""],
            ["准确率 accuracy", "(TP + TN) / 全部样本", "必须同时有正样本和负样本。", ""],
            ["误报率 false_positive_rate", "FP / (TN + FP)", "至少覆盖高峰上下客、空轿厢、光照变化、网络波动。", ""],
            ["漏报率 false_negative_rate", "FN / (TP + FN)", "漏报要保留现场视频或截图，说明人、门、运动状态。", ""],
        ],
        widths_cm=[4.2, 5.0, 13.0, 3.5],
    )
    add_note(
        doc,
        "当前能不能测试准确性和低误报",
        "可以开始测试和采样，但不能只凭一两次演示宣布准确率或低误报。现场要把每一次困人、挡门、正常上下客、空轿厢和异常码流都按 TP、FP、TN、FN 记录下来，研发侧再用统一脚本统计。",
    )


def add_test_sequence(doc: Document) -> None:
    add_heading(doc, "八、现场推荐测试顺序")
    add_table(
        doc,
        [
            ["步骤", "动作", "通过标准", "留存资料"],
            ["1", "安装或解压并启动系统。", "首页、/health、/docs 可访问。", "启动截图、health截图。"],
            ["2", "新增 1 台测试电梯，填写 RTSP、厂家、位置、责任人。", "保存后刷新仍存在。", "电梯列表和详情页截图。"],
            ["3", "启动监控并等待最新帧。", "latest_frame_available 为 true，画面不冻结。", "当前画面截图、diagnostics。"],
            ["4", "绘制并保存 ROI。", "保存后不重启仍可见，roi_health 正常。", "ROI截图、roi_health文本。"],
            ["5", "重启系统后读回 ROI。", "ROI 仍可见，坐标不漂移。", "重启前后对比截图。"],
            ["6", "做门状态基线。", "开门、关门、半开门状态与系统判断基本一致。", "三种状态截图和门缝方差。"],
            ["7", "做挡门正负样本。", "正样本触发，负样本不误报。", "报警记录、截图、记录表。"],
            ["8", "做困人正负样本。", "满足前提时触发，不满足前提时不触发。", "报警记录、截图、记录表。"],
            ["9", "做异常码流测试。", "断网、重连、冻结期间不新增识别误报。", "stream_state、last_error、日志。"],
            ["10", "整理回传资料。", "每个问题都能复现或有证据说明。", "Word记录表、日志、截图、视频。"],
        ],
        widths_cm=[1.7, 7.2, 9.0, 7.8],
    )


def add_record_forms(doc: Document) -> None:
    add_heading(doc, "九、现场测试记录表")
    add_table(
        doc,
        [
            ["时间", "电梯编号", "测试类型", "人工结论", "系统结论", "TP/FP/TN/FN", "证据路径", "备注"],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
            ["", "", "ROI/门状态/挡门/困人/码流", "", "", "", "", ""],
        ],
        widths_cm=[3.0, 2.8, 4.6, 4.2, 4.0, 2.8, 4.1, 2.3],
        font_size=8.4,
    )
    doc.add_page_break()
    add_heading(doc, "十、问题回传清单")
    add_table(
        doc,
        [
            ["资料", "是否必须", "说明"],
            ["现场测试人员测试说明 Word 或拍照版", "必须", "把本文件中的记录表填完，不能只口头反馈。"],
            ["报警记录截图", "必须", "包含报警类型、时间、电梯编号、处理状态。"],
            ["原始画面或报警截图", "必须", "尽量包含 ROI、门状态、人员位置。"],
            ["diagnostics", "必须", "至少包含 stream_state、last_error、roi_health、latest_frame_available。"],
            ["logs 目录", "建议", "无法定位时打包回传整个 logs 目录。"],
            ["现场短视频", "建议", "用于判断误报、漏报、门状态、人员动作和画面冻结。"],
        ],
        widths_cm=[7.0, 3.0, 15.7],
    )


def build_document() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    set_document_layout(doc)
    add_cover(doc)
    add_version_focus(doc)
    add_installation(doc)
    doc.add_page_break()
    add_camera_and_roi(doc)
    doc.add_page_break()
    add_diagnostics(doc)
    doc.add_page_break()
    add_recognition_tests(doc)
    doc.add_page_break()
    add_accuracy_section(doc)
    doc.add_page_break()
    add_test_sequence(doc)
    doc.add_page_break()
    add_record_forms(doc)
    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


def main() -> int:
    output = build_document()
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
