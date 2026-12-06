from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil

from docx import Document
from docx.enum.section import WD_ORIENTATION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "doc"
DOCS_DIR = ROOT / "docs"
DOCUMENT_NAME = "电梯监控系统-试点现场联调操作说明及测试验收表.docx"
OUTPUT_PATH = OUTPUT_DIR / DOCUMENT_NAME
DOCS_PATH = DOCS_DIR / DOCUMENT_NAME

FONT = "Microsoft YaHei"
ACCENT_DARK = "173B63"
ACCENT = "1F4E79"
LIGHT_BLUE = "EAF2FB"
LIGHT_GRAY = "F6F8FB"
LIGHT_GREEN = "EAF7EF"
LIGHT_YELLOW = "FFF2CC"
TEXT = "101828"
MUTED = "667085"


def set_font(run, size: float = 9.2, *, bold: bool = False, color: str = TEXT) -> None:
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def set_layout(doc: Document) -> None:
    section = doc.sections[0]
    section.orientation = WD_ORIENTATION.LANDSCAPE
    section.page_width = Cm(29.7)
    section.page_height = Cm(21.0)
    section.left_margin = Cm(1.35)
    section.right_margin = Cm(1.35)
    section.top_margin = Cm(1.25)
    section.bottom_margin = Cm(1.15)

    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(9.2)

    for style_name, size, color in [
        ("Title", 24, ACCENT_DARK),
        ("Heading 1", 15, ACCENT_DARK),
        ("Heading 2", 11.5, ACCENT),
        ("Heading 3", 10.2, ACCENT),
    ]:
        style = doc.styles[style_name]
        style.font.name = FONT
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run("电梯监控系统 | 试点现场联调操作说明及测试验收表")
    set_font(run, 8.2, color=MUTED)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("现场测试版资料：系统输出为辅助预警，所有结论以人工复核和证据留存为准")
    set_font(run, 8.0, color=MUTED)


def shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)


def set_cell_margins(cell, top: int = 80, start: int = 100, bottom: int = 80, end: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in {"top": top, "start": start, "bottom": bottom, "end": end}.items():
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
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
    width_cm: float | None = None,
    bold: bool = False,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
    size: float = 8.8,
    color: str = TEXT,
) -> None:
    if width_cm is not None:
        set_cell_width(cell, width_cm)
    cell.text = ""
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    set_cell_margins(cell)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.06
    parts = str(text).split("\n")
    for index, part in enumerate(parts):
        if index:
            paragraph.add_run().add_break()
        run = paragraph.add_run(part)
        set_font(run, size, bold=bold, color=color)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    para = doc.add_paragraph(text, style=f"Heading {level}")
    para.paragraph_format.keep_with_next = True
    para.paragraph_format.space_before = Pt(4 if level == 1 else 2)
    para.paragraph_format.space_after = Pt(3)


def add_paragraph(doc: Document, text: str, *, size: float = 9.2) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.space_after = Pt(3)
    para.paragraph_format.line_spacing = 1.12
    run = para.add_run(text)
    set_font(run, size)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        para = doc.add_paragraph(style="List Bullet")
        para.paragraph_format.space_after = Pt(1)
        para.paragraph_format.line_spacing = 1.08
        run = para.add_run(item)
        set_font(run, 9.0)


def add_numbered(doc: Document, items: list[str]) -> None:
    for item in items:
        para = doc.add_paragraph(style="List Number")
        para.paragraph_format.space_after = Pt(1)
        para.paragraph_format.line_spacing = 1.08
        run = para.add_run(item)
        set_font(run, 9.0)


def add_table(
    doc: Document,
    rows: list[list[str]],
    widths: list[float],
    *,
    header_fill: str = LIGHT_BLUE,
    font_size: float = 8.5,
    zebra: bool = True,
) -> None:
    table = doc.add_table(rows=1, cols=len(rows[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    for index, value in enumerate(rows[0]):
        cell = table.rows[0].cells[index]
        shade_cell(cell, header_fill)
        set_cell_text(
            cell,
            value,
            width_cm=widths[index],
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            size=font_size,
            color=ACCENT_DARK,
        )

    for row_index, row in enumerate(rows[1:], start=1):
        cells = table.add_row().cells
        for column_index, value in enumerate(row):
            cell = cells[column_index]
            if zebra and row_index % 2 == 0:
                shade_cell(cell, "FBFCFE")
            align = WD_ALIGN_PARAGRAPH.CENTER if column_index in (0, len(row) - 1) else WD_ALIGN_PARAGRAPH.LEFT
            set_cell_text(cell, value, width_cm=widths[column_index], align=align, size=font_size)
    doc.add_paragraph()


def add_note(doc: Document, title: str, body: str, *, fill: str = LIGHT_YELLOW) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    cell = table.rows[0].cells[0]
    set_cell_width(cell, 26.4)
    shade_cell(cell, fill)
    set_cell_text(cell, f"{title}\n{body}", size=9.0)
    cell.paragraphs[0].runs[0].bold = True
    cell.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(ACCENT_DARK)
    doc.add_paragraph()


def add_cover(doc: Document) -> None:
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(12)
    run = title.add_run("电梯监控系统\n试点现场联调操作说明及测试验收表")
    set_font(run, 24, bold=True, color=ACCENT_DARK)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for line in [
        "适用对象：现场测试人员、实施工程师、项目负责人",
        "覆盖场景：安装启动、RTSP接入、ROI标定、抓拍诊断、挡门识别、困人识别、报警工单、证据留存",
        f"生成时间：{datetime.now():%Y-%m-%d %H:%M}",
    ]:
        run = subtitle.add_run(line + "\n")
        set_font(run, 10.8, color="344054")

    add_table(
        doc,
        [
            ["项目", "说明"],
            ["文档用途", "现场人员按本说明逐条操作、逐条填报；研发侧根据回传表格、截图、日志和 diagnostics 复核问题。"],
            ["系统定位", "当前版本为辅助预警与现场联调验证系统，不替代轿厢紧急呼叫、人工值守、物业和维保应急流程。"],
            ["试点目标", "先完成一台真实电梯最小闭环，再扩展多台；先证明稳定接入和可复核证据，再讨论识别准确率。"],
            ["通过口径", "安装包可启动、真实 RTSP 可稳定取帧、ROI 可保存读回、关键报警与工单闭环可完成、问题可留证据。"],
        ],
        widths=[4.0, 20.8],
        font_size=9.4,
    )
    add_note(
        doc,
        "现场安全边界",
        "任何困人、挡门、异常停梯或乘客求助情况，现场必须优先执行既有人工应急流程。本系统报警只作为辅助发现和复核线索，不作为唯一判断依据。",
    )
    doc.add_page_break()


def add_scope_and_preconditions(doc: Document) -> None:
    add_heading(doc, "一、试点联调范围和准备项")
    add_table(
        doc,
        [
            ["类别", "现场要求", "测试人员填写"],
            ["主机环境", "Windows 10/11，64位；关闭自动睡眠、锁屏、网卡省电；磁盘可写且空间充足。", ""],
            ["软件包", "使用本次生成的安装包或绿色包；每次换包前备份旧版本 data、logs、config。", ""],
            ["摄像机", "优先 H.264、子码流或 720P；RTSP 已用 VLC/厂家工具连续播放 10 分钟以上。", ""],
            ["网络", "优先有线局域网；记录摄像机 IP、端口、账号、通道、主/子码流地址来源。", ""],
            ["人员分工", "至少 1 人操作系统，1 人观察现场，1 人记录表格和证据路径。", ""],
            ["安全流程", "确认现场仍保留轿厢呼叫、物业/维保应急流程和人工复核。", ""],
        ],
        widths=[3.5, 15.5, 7.2],
    )
    add_note(
        doc,
        "不计入识别准确率的情况",
        "RTSP 断线、画面冻结、ROI 缺失、门状态基线错误、摄像机角度临时变化、光照严重异常时，只记录为环境或链路问题，不直接计入困人/挡门识别准确率。",
        fill=LIGHT_BLUE,
    )


def add_install_steps(doc: Document) -> None:
    add_heading(doc, "二、安装包启动与基础连通验证")
    add_numbered(
        doc,
        [
            "运行 ElevatorMonitor-win-x64-setup.exe。若只是临时联调，也可解压 ElevatorMonitor-win-x64-portable.zip 后运行 ElevatorMonitor.exe。",
            "启动后等待 5 到 15 秒，浏览器访问 http://127.0.0.1:8000。",
            "访问 http://127.0.0.1:8000/health，确认返回 healthy。",
            "访问 http://127.0.0.1:8000/docs，确认 API 文档可打开。",
            "进入系统首页、电梯管理、报警记录、工单管理、系统设置、验证工作台，确认页面不白屏、不 404。",
            "如启用了写入登录，在登录页输入操作令牌和操作人姓名；后续新增、修改、启停、校准、报警处理等操作应受保护。",
        ]
    )
    add_table(
        doc,
        [
            ["验证项", "通过标准", "现场结果", "证据"],
            ["安装或解压", "目标目录包含 ElevatorMonitor.exe，启动窗口无明显报错。", "", ""],
            ["首页访问", "http://127.0.0.1:8000 可打开。", "", ""],
            ["健康检查", "/health 返回 healthy。", "", ""],
            ["接口文档", "/docs 可打开。", "", ""],
            ["页面路由", "首页、电梯、报警、工单、设置、验证工作台均可打开。", "", ""],
        ],
        widths=[4.0, 11.5, 5.2, 5.4],
    )


def add_elevator_onboarding(doc: Document) -> None:
    add_heading(doc, "三、电梯接入、RTSP 与 ROI 标定")
    add_table(
        doc,
        [
            ["步骤", "操作", "通过标准", "异常处理"],
            ["1", "进入“电梯管理”，点击设备接入向导或新增电梯。", "保存后列表可看到该电梯。", "保存失败时检查写入登录、必填项和端口占用。"],
            ["2", "填写名称、楼栋/楼层、RTSP地址、摄像机厂家/型号、责任人。", "详情页字段与填写值一致。", "RTSP 账号密码不要只口头记录，需由现场保管。"],
            ["3", "启动监控，等待首帧。", "latest_frame_available=true，抓拍能看到实时画面。", "失败时先用 VLC 验证 RTSP，再看 diagnostics.last_error。"],
            ["4", "绘制门缝ROI、人员检测ROI、屏蔽区。", "保存后不重启页面仍能看到 ROI。", "ROI 不可见时导出 diagnostics，记录 frame_shape 和坐标。"],
            ["5", "执行自动校准或门状态基线确认。", "校准返回参数，刷新后仍可读回。", "失败时记录画面、门状态、光照、错误信息。"],
            ["6", "重启监控或重启系统后复查。", "ROI、阈值、电梯台账不丢失。", "若丢失，备份 data/config/logs 后再复现。"],
        ],
        widths=[1.7, 8.4, 8.0, 8.0],
    )
    add_table(
        doc,
        [
            ["ROI类型", "绘制要求", "现场结果", "截图路径"],
            ["门缝ROI", "覆盖门缝变化最明显区域，避开广告屏、强反光和乘客高频活动区。", "", ""],
            ["人员检测ROI", "覆盖轿厢内人员可能停留区域，不能只画很小一块地面。", "", ""],
            ["屏蔽区", "覆盖广告屏、楼层屏、强反光、固定闪烁区域。", "", ""],
            ["楼层显示ROI", "有清晰楼层屏时再标定，仅作为运行状态辅助。", "", ""],
        ],
        widths=[3.6, 12.0, 5.0, 5.4],
    )


def add_diagnostics_guide(doc: Document) -> None:
    add_heading(doc, "四、诊断信息读取说明")
    add_table(
        doc,
        [
            ["诊断字段", "正常表现", "异常时处理"],
            ["latest_frame_available", "true，抓拍画面为当前画面。", "false 时先不做识别测试，检查 RTSP 和 last_error。"],
            ["stream_state", "streaming 或稳定读帧状态。", "reconnecting、stale、error、waiting_for_frame 时先处理码流。"],
            ["frozen_frame_suspected", "false。", "true 表示疑似冻结帧，此时应暂停新增识别报警，检查网络和码流。"],
            ["last_error", "为空或仅有历史短暂错误。", "出现 timeout、bytestream、frame_read_failed 时，降码率或切子码流。"],
            ["roi_health", "ROI present、in_frame、frame_shape 匹配。", "missing/out_of_frame 时重新标定 ROI，并记录画面尺寸。"],
            ["read_failures", "不持续增长。", "持续增长说明链路不稳定，不评价识别准确率。"],
        ],
        widths=[5.0, 9.8, 11.2],
    )


def add_scenario_tests(doc: Document) -> None:
    add_heading(doc, "五、按现场使用场景逐条测试验证")
    add_paragraph(doc, "下面每一条都要记录“人工观察结论”和“系统结论”。若两者不一致，必须保留截图、diagnostics 和必要的短视频。")
    add_table(
        doc,
        [
            ["编号", "使用场景", "测试动作", "期望系统表现", "现场结果"],
            ["S1", "值守人员日常开机", "启动系统并打开大屏。", "大屏显示电梯状态、报警摘要、工单态势；无白屏。", ""],
            ["S2", "新增一台电梯", "新增电梯并绑定责任人。", "列表、详情、配置页均能读到该电梯。", ""],
            ["S3", "实时查看轿厢", "启动监控并打开详情页。", "抓拍、预览、诊断信息可刷新。", ""],
            ["S4", "调整现场 ROI", "监控运行中保存 ROI。", "ROI 不重启即可生效；重启后仍可读回。", ""],
            ["S5", "正常上下客", "人员进出，门在阈值内关闭。", "不触发挡门或困人报警。", ""],
            ["S6", "持续挡门", "门打开且人员/物体持续挡门超过阈值。", "触发挡门报警，产生报警记录和证据。", ""],
            ["S7", "疑似困人", "门关闭、轿厢静止、人员持续停留超过困人阈值。", "触发困人报警，产生报警、工单和证据。", ""],
            ["S8", "空轿厢静止", "门关闭、无人、静止超过阈值。", "不触发困人报警。", ""],
            ["S9", "正常运行", "门关闭后电梯运行，画面有运行光流或楼层变化。", "不触发困人报警。", ""],
            ["S10", "码流异常", "短时断网、切码流或模拟画面冻结。", "诊断提示异常；异常期间不新增识别误报。", ""],
            ["S11", "报警处理", "对报警执行开始处理、解决、关闭。", "状态流转正确，审计日志可查。", ""],
            ["S12", "工单跟进", "分派责任人、添加备注、催办、关闭工单。", "工单时间线和审计日志完整。", ""],
            ["S13", "证据导出", "下载报警证据包、验证工作台导出验收包。", "ZIP 能下载并包含报告/索引/截图引用。", ""],
            ["S14", "系统重启恢复", "停止并重新启动系统。", "电梯、ROI、配置、报警、工单数据不丢失。", ""],
        ],
        widths=[1.7, 4.2, 7.0, 8.5, 4.7],
        font_size=8.0,
    )


def add_alarm_tests(doc: Document) -> None:
    add_heading(doc, "六、挡门与困人专项验收记录")
    add_table(
        doc,
        [
            ["编号", "专项", "场景", "人工结论", "系统结论", "TP/FP/TN/FN", "证据路径", "备注"],
            ["DB-P1", "挡门", "门开启，人员/物体持续挡门超过阈值。", "", "", "", "", ""],
            ["DB-N1", "挡门", "正常上下客，门在阈值内关闭。", "", "", "", "", ""],
            ["DB-N2", "挡门", "光照变化、广告屏变化、轿厢内人员活动。", "", "", "", "", ""],
            ["TR-P1", "困人", "门关闭、静止、人员持续停留超过阈值。", "", "", "", "", ""],
            ["TR-P2", "困人", "人员动作较少但仍位于检测区内。", "", "", "", "", ""],
            ["TR-N1", "困人", "门关闭后电梯正常运行。", "", "", "", "", ""],
            ["TR-N2", "困人", "空轿厢静止超过阈值。", "", "", "", "", ""],
            ["TR-N3", "困人", "门打开或正常上下客。", "", "", "", "", ""],
        ],
        widths=[1.8, 2.2, 6.4, 3.6, 3.6, 2.6, 4.3, 2.0],
        font_size=7.9,
    )
    add_note(
        doc,
        "TP/FP/TN/FN 填写口径",
        "TP=真实异常且系统报警；FP=真实正常但系统报警；TN=真实正常且系统不报警；FN=真实异常但系统未报警。没有人工观察结论和证据路径的记录，不纳入统计。",
        fill=LIGHT_GREEN,
    )


def add_acceptance_forms(doc: Document) -> None:
    add_heading(doc, "七、现场测试验收表")
    add_table(
        doc,
        [
            ["序号", "验收项", "测试方法", "通过标准", "结果", "问题编号/备注"],
            ["1", "安装包启动", "运行安装包或绿色包。", "系统启动，首页可访问。", "通过 / 不通过", ""],
            ["2", "健康检查", "访问 /health。", "返回 healthy。", "通过 / 不通过", ""],
            ["3", "页面访问", "打开首页、电梯、报警、工单、设置、验证工作台。", "页面均可打开且无白屏。", "通过 / 不通过", ""],
            ["4", "新增电梯", "新增 1 台真实 RTSP 电梯。", "列表和详情页可读回。", "通过 / 不通过", ""],
            ["5", "RTSP首帧", "启动监控并刷新诊断。", "latest_frame_available=true。", "通过 / 不通过", ""],
            ["6", "抓拍下载", "调用页面下载抓拍。", "图片可打开且为实时画面。", "通过 / 不通过", ""],
            ["7", "ROI保存", "保存门缝、人员、屏蔽区 ROI。", "保存后显示正确。", "通过 / 不通过", ""],
            ["8", "ROI重启读回", "重启系统后打开配置页。", "ROI 不丢失、不漂移。", "通过 / 不通过", ""],
            ["9", "自动校准", "运行自动校准。", "成功返回参数或给出明确失败原因。", "通过 / 不通过", ""],
            ["10", "挡门报警", "执行 DB-P1。", "触发挡门报警并生成证据。", "通过 / 不通过", ""],
            ["11", "困人报警", "执行 TR-P1。", "触发困人报警并生成工单。", "通过 / 不通过", ""],
            ["12", "负样本低误报", "执行 DB-N/TR-N 场景。", "不出现明显误报。", "通过 / 不通过", ""],
            ["13", "报警处理", "开始处理、解决、关闭报警。", "状态正确，审计可查。", "通过 / 不通过", ""],
            ["14", "工单闭环", "分派、备注、催办、关闭。", "时间线完整。", "通过 / 不通过", ""],
            ["15", "证据导出", "下载报警证据包和验收包。", "ZIP 可打开，内容完整。", "通过 / 不通过", ""],
            ["16", "重启恢复", "重启应用或主机。", "配置、数据库、页面均正常。", "通过 / 不通过", ""],
        ],
        widths=[1.5, 3.4, 7.1, 7.0, 3.0, 4.0],
        font_size=7.8,
    )
    doc.add_page_break()
    add_heading(doc, "八、问题记录表")
    add_table(
        doc,
        [
            ["问题编号", "时间", "电梯编号", "现象描述", "复现步骤", "证据路径", "现场临时处理", "状态"],
            ["P-001", "", "", "", "", "", "", "新建/处理中/已关闭"],
            ["P-002", "", "", "", "", "", "", "新建/处理中/已关闭"],
            ["P-003", "", "", "", "", "", "", "新建/处理中/已关闭"],
            ["P-004", "", "", "", "", "", "", "新建/处理中/已关闭"],
            ["P-005", "", "", "", "", "", "", "新建/处理中/已关闭"],
            ["P-006", "", "", "", "", "", "", "新建/处理中/已关闭"],
        ],
        widths=[2.0, 2.8, 2.8, 5.2, 5.0, 4.0, 3.2, 2.0],
        font_size=7.6,
    )


def add_signoff(doc: Document) -> None:
    add_heading(doc, "九、试点结论和签字")
    add_table(
        doc,
        [
            ["结论项", "选择", "说明"],
            ["是否允许进入有限试点运行", "允许 / 暂不允许", ""],
            ["是否完成至少一台电梯最小成功闭环", "完成 / 未完成", ""],
            ["是否具备正式交付条件", "具备 / 不具备", "通常需要真实 RTSP 证据、报警效果报告、稳定性和运维演练后再判断。"],
            ["下一轮重点", "RTSP / ROI / 算法 / 工单 / 语音 / 公众号 / 运维 / 其他", ""],
        ],
        widths=[7.0, 6.0, 13.0],
    )
    add_table(
        doc,
        [
            ["角色", "姓名/签字", "日期", "备注"],
            ["现场测试人员", "", "", ""],
            ["现场负责人", "", "", ""],
            ["研发确认人", "", "", ""],
            ["项目负责人", "", "", ""],
        ],
        widths=[5.0, 8.0, 5.0, 8.0],
    )


def build_document() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    set_layout(doc)
    add_cover(doc)
    add_scope_and_preconditions(doc)
    doc.add_page_break()
    add_install_steps(doc)
    doc.add_page_break()
    add_elevator_onboarding(doc)
    doc.add_page_break()
    add_diagnostics_guide(doc)
    add_scenario_tests(doc)
    doc.add_page_break()
    add_alarm_tests(doc)
    doc.add_page_break()
    add_acceptance_forms(doc)
    doc.add_page_break()
    add_signoff(doc)
    doc.save(OUTPUT_PATH)
    shutil.copy2(OUTPUT_PATH, DOCS_PATH)
    return OUTPUT_PATH


def main() -> int:
    output_path = build_document()
    print(output_path)
    print(DOCS_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
