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
OUTPUT_PATH = OUTPUT_DIR / "中海物业-AI竞赛参赛建议与项目功能汇报.docx"

FONT_NAME = "Microsoft YaHei"
ACCENT = "174A7C"
ACCENT_DARK = "12314D"
LIGHT_BLUE = "EAF3FB"
LIGHT_GREEN = "EDF7ED"
LIGHT_YELLOW = "FFF4D6"
LIGHT_GRAY = "F6F8FB"
TEXT = "101828"
MUTED = "667085"


def set_font(run, size: float = 10.5, *, bold: bool = False, color: str = TEXT) -> None:
    run.font.name = FONT_NAME
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def set_document_layout(doc: Document) -> None:
    section = doc.sections[0]
    section.orientation = WD_ORIENTATION.PORTRAIT
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)

    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    normal.font.size = Pt(10.5)

    for style_name, size, color in [
        ("Title", 22, ACCENT_DARK),
        ("Heading 1", 16, ACCENT_DARK),
        ("Heading 2", 13, ACCENT),
        ("Heading 3", 11.5, ACCENT),
    ]:
        style = doc.styles[style_name]
        style.font.name = FONT_NAME
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header.add_run("中海物业 | AI竞赛参赛建议与项目功能汇报")
    set_font(header_run, 9, color=MUTED)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_run = footer.add_run("内部汇报材料 | 当前项目定位为辅助预警与服务闭环平台，不替代既有应急系统")
    set_font(footer_run, 8.5, color=MUTED)


def shade_cell(cell, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), color)


def set_cell_margins(cell, top: int = 80, start: int = 100, bottom: int = 80, end: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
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
    width_cm: float | None = None,
    bold: bool = False,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
    size: float = 10,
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
    paragraph.paragraph_format.line_spacing = 1.1
    for index, line in enumerate(str(text).split("\n")):
        if index:
            paragraph.add_run().add_break()
        run = paragraph.add_run(line)
        set_font(run, size, bold=bold, color=color)


def add_table(
    doc: Document,
    rows: list[list[str]],
    widths_cm: list[float],
    *,
    header_fill: str = LIGHT_BLUE,
    font_size: float = 9.2,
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
            width_cm=widths_cm[index],
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            size=font_size,
            color=ACCENT_DARK,
        )

    for row_index, row in enumerate(rows[1:], start=1):
        cells = table.add_row().cells
        for column_index, value in enumerate(row):
            cell = cells[column_index]
            if row_index % 2 == 0:
                shade_cell(cell, LIGHT_GRAY)
            align = WD_ALIGN_PARAGRAPH.CENTER if column_index == 0 else WD_ALIGN_PARAGRAPH.LEFT
            set_cell_text(cell, value, width_cm=widths_cm[column_index], align=align, size=font_size)

    doc.add_paragraph()


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(text, style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.space_before = Pt(6 if level == 1 else 3)
    paragraph.paragraph_format.space_after = Pt(3)


def add_paragraph(doc: Document, text: str, *, size: float = 10.5, bold: bool = False) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.18
    run = paragraph.add_run(text)
    set_font(run, size, bold=bold)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(1)
        paragraph.paragraph_format.line_spacing = 1.12
        run = paragraph.add_run(item)
        set_font(run, 10.2)


def add_numbered(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(1)
        paragraph.paragraph_format.line_spacing = 1.12
        run = paragraph.add_run(item)
        set_font(run, 10.2)


def add_note(doc: Document, title: str, body: str, *, fill: str = LIGHT_YELLOW) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    cell = table.rows[0].cells[0]
    shade_cell(cell, fill)
    set_cell_text(cell, f"{title}\n{body}", width_cm=16.8, size=9.8)
    first_run = cell.paragraphs[0].runs[0]
    first_run.bold = True
    first_run.font.color.rgb = RGBColor.from_string(ACCENT_DARK)
    doc.add_paragraph()


def add_cover(doc: Document) -> None:
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(30)
    run = title.add_run("中海物业\nAI竞赛参赛建议与项目功能汇报")
    set_font(run, 24, bold=True, color=ACCENT_DARK)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_before = Pt(12)
    for line in [
        "项目建议名称：中海物业 AI+电梯场景辅助预警与服务闭环平台",
        "适用用途：向公司领导汇报参赛价值、项目能力和申请事项",
        f"编制时间：{datetime.now():%Y年%m月%d日}",
    ]:
        subtitle_run = subtitle.add_run(line + "\n")
        set_font(subtitle_run, 12, color="344054")

    add_table(
        doc,
        [
            ["项目", "内容"],
            ["竞赛名称", "第二届 AI+物业场景应用推广创新大赛"],
            ["大赛主题", "智联物业·创享未来—AI 赋能物业服务新生态"],
            ["适配类别", "B 类应用方；场景类别优先建议申报“智能安防与安全管理”中的电梯安全场景"],
            ["核心提交物", "项目 BP、功能演示视频、路演答辩材料、实景测试展示方案"],
            ["汇报结论", "建议以中海物业名义参赛，但口径应突出“AI+物业服务场景落地”和“辅助预警+闭环运营”，避免夸大为替代应急系统的生命安全产品。"],
        ],
        widths_cm=[4.0, 12.8],
        font_size=9.8,
    )
    add_note(
        doc,
        "重要判断",
        "从赛事规则看，评审不仅看技术创新，还看场景落地度、商业价值、用户体验和实景测试表现。当前项目最适合讲“物业场景真实需求 + 已有闭环能力 + 低改造成本可复制推广”，而不是单纯讲算法识别。",
    )
    doc.add_page_break()


def add_competition_analysis(doc: Document) -> None:
    add_heading(doc, "一、赛事匹配度与参赛建议")
    add_paragraph(
        doc,
        "结合赛事实施方案，本项目与大赛主题、应用方赛道和“电梯安全”场景高度匹配。比赛明确设置了“智能安防与安全管理”类别，并将“电梯安全”列为典型场景；评分维度中，技术创新性和场景落地度各占 30%，且实景测试单独占 20%，这与本项目当前“已有系统、已有交付包、可进入现场测试”的成熟度特征比较契合。"
    )
    add_table(
        doc,
        [
            ["匹配项", "赛事要求", "本项目对应情况"],
            ["参赛主体", "B 类应用方：物业公司、地产科技、智能硬件厂商等", "中海物业可直接以应用方身份参赛，主体适配明确"],
            ["场景类别", "智能安防与安全管理，含电梯安全", "项目聚焦电梯困人、挡门、异常停梯辅助预警，场景直接命中"],
            ["评审重点", "技术创新性、场景落地度、商业价值、用户体验", "项目兼具算法能力、物业场景闭环和可复制交付思路"],
            ["比赛形式", "初赛路演 + 决赛实景测试", "系统已有现场测试包、诊断、验收、证据导出能力，便于实景展示"],
            ["提交材料", "项目 BP、演示视频、原创性", "现有系统界面、告警链路、语音链路、工单闭环均可形成可视化素材"],
        ],
        widths_cm=[3.0, 5.5, 8.3],
    )
    add_numbered(
        doc,
        [
            "建议以“中海物业 AI+电梯场景辅助预警与服务闭环平台”作为主口径参赛，不建议只报成“单一算法识别项目”。",
            "建议申报方向优先选择“智能安防与安全管理”，并在汇报中同时带出其对设施运维和客户服务体验的延伸价值。",
            "建议领导支持组织项目 BP、演示视频、现场路演脚本和实景测试样机准备，尽快在 2026 年 6 月 15 日前完成报名与材料提交。",
        ]
    )


def add_positioning(doc: Document) -> None:
    add_heading(doc, "二、项目总体定位")
    add_paragraph(
        doc,
        "本项目当前最稳妥、最真实的定位是“基于视频分析的电梯辅助预警与服务闭环平台”。它不是替代轿厢紧急呼叫、人工值守和物业应急机制的独立安全系统，而是利用既有摄像机和本地软件能力，对困人、挡门、异常停梯等高频风险场景进行辅助发现、语音干预、证据留存、工单联动和联调验收支撑。"
    )
    add_note(
        doc,
        "对外表述边界",
        "建议统一使用“辅助预警”“场景验证”“运营闭环”“服务提效”“低改造试点复制”等词汇，不建议直接使用“自动救援”“完全替代人工”“生命安全级闭环判定”等表述。",
        fill=LIGHT_GREEN,
    )


def add_function_modules(doc: Document) -> None:
    add_heading(doc, "三、项目当前已实现的功能模块")
    add_table(
        doc,
        [
            ["功能模块", "当前已实现能力", "业务价值"],
            ["1. 电梯台账与多设备管理", "支持新增电梯、维护楼栋位置、RTSP 地址、摄像机厂商型号、责任人等基础信息。", "为多项目、多电梯接入打基础，便于统一管理。"],
            ["2. 实时视频监控与抓拍", "支持真实 RTSP 码流接入、监控启停、实时抓拍、运行状态查看。", "让值守人员看到“现场真实画面”，不是纯离线算法。"],
            ["3. ROI 标定与动态配置", "支持门缝 ROI、人员检测 ROI、屏蔽区标定与保存，支持运行中调整与重启后读回。", "适配不同轿厢视角，降低误报、提升现场可调优能力。"],
            ["4. 困人疑似检测与正式报警", "基于门状态、静止状态、人员存在等条件形成困人疑似和正式报警。", "帮助物业更早发现疑似困人风险并形成记录。"],
            ["5. 困人安抚提示", "支持 trap_tip 语音安抚提示，先安抚再进入正式报警链路。", "体现物业服务温度，提升乘客体验。"],
            ["6. 挡门警示", "支持 door_block 挡门场景识别与语音警示。", "减少电梯误用和高频投诉场景。"],
            ["7. 海康本地摄像机语音链路", "已打通海康本地兼容链路，优先走摄像机外放；支持 DS-IPC-K34H-LT 现场测试主线。", "形成区别于普通 PC 播报的场景化干预能力。"],
            ["8. 告警列表与告警详情", "支持报警列表、类型筛选、详情查看、待处理状态管理。", "让报警从“发现”进入“可处理”。"],
            ["9. 告警证据留存", "支持报警抓拍、检测快照、证据包 ZIP 导出。", "便于复盘、验收、培训和对内汇报。"],
            ["10. 工单自动建单与跟进", "报警可联动工单，支持责任人分派、备注、催办、状态流转。", "把 AI 发现连接到物业执行闭环。"],
            ["11. 审计日志与追踪", "支持对关键操作和工单生命周期进行审计查看。", "满足管理留痕和责任追溯要求。"],
            ["12. 现场诊断与验收工作台", "支持诊断信息查看、健康检查、验证清单、验收材料导出。", "有利于现场测试成功和后续规模复制。"],
            ["13. 扩展告警能力", "已扩展轿厢异物、反复开关门等告警类型。", "为后续从单点功能向平台化演进预留空间。"],
        ],
        widths_cm=[3.8, 7.2, 5.8],
        font_size=8.8,
    )


def add_advantages(doc: Document) -> None:
    add_heading(doc, "四、项目优势与特点")
    add_bullets(
        doc,
        [
            "贴近物业真实场景。项目不是抽象算法演示，而是围绕电梯困人、挡门、异常停梯、现场值守、工单跟进等物业高频痛点设计。",
            "低改造成本。优先复用现有摄像机和本地链路，特别是海康兼容链路，减少对整梯改造和新增硬件的依赖。",
            "可形成完整业务闭环。系统不仅能识别风险，还能进行语音提示、生成报警、沉淀证据、联动工单和保留审计记录。",
            "便于实景测试展示。已有安装包、绿色版、现场测试清单、快速启动文档、验收表单和诊断导出能力，适合比赛路演与现场核验。",
            "具备平台化延展空间。当前主线已打通电梯安全场景，后续可向多品牌摄像机、多社区、多类设施告警扩展。",
            "符合中海物业品牌价值。项目体现了中海物业“用 AI 提升服务品质、风险治理和运营效率”的方向，而不只是展示单点技术能力。",
        ]
    )
    add_table(
        doc,
        [
            ["对比维度", "本项目特点", "汇报时建议强调"],
            ["与普通监控的区别", "从“看见画面”升级为“辅助识别 + 语音干预 + 闭环处置”", "这是物业服务效率提升，而不是单纯加摄像头"],
            ["与纯算法 Demo 的区别", "有 UI、有规则、有语音、有工单、有验收文档", "项目可用于试点展示，成熟度更高"],
            ["与重硬件方案的区别", "优先利用现有摄像机和软件部署", "对存量项目改造更友好，推广门槛更低"],
        ],
        widths_cm=[3.4, 6.4, 7.0],
    )


def add_competition_story(doc: Document) -> None:
    add_heading(doc, "五、建议的参赛亮点表达")
    add_paragraph(
        doc,
        "建议将项目包装成“中海物业在存量社区和楼宇场景中，以 AI 视频分析驱动电梯风险辅助治理与服务闭环升级”的实践案例。汇报重点不应停留在识别率，而应呈现一个完整的物业业务故事：在不大规模更换设备的前提下，利用 AI 能力提升对电梯异常场景的发现能力、响应效率、证据沉淀和服务体验。"
    )
    add_numbered(
        doc,
        [
            "亮点一：AI 从“看监控”升级到“能提醒、能留痕、能派单、能复盘”。",
            "亮点二：项目已具备现场联调和试点验证基础，不是 PPT 概念。", 
            "亮点三：在电梯安全这一物业敏感场景中，以辅助预警方式更容易落地，也更利于规模复制。",
            "亮点四：海康本地主线已跑通，适合先做稳定示范，再逐步扩展多品牌。",
            "亮点五：中海物业作为应用方参赛，天然具备真实场景、真实需求和后续试点延展的说服力。",
        ]
    )


def add_risks(doc: Document) -> None:
    add_heading(doc, "六、当前成熟度、边界与风险提示")
    add_table(
        doc,
        [
            ["事项", "当前判断", "建议"],
            ["项目成熟度", "已具备可演示、可试点、可联调基础，不属于从 0 到 1 的概念阶段。", "可参赛，但建议以“试点型创新应用”口径申报。"],
            ["算法效果", "已有功能闭环，但不同现场仍需继续积累正负样本和验证数据。", "比赛路演不要承诺过高识别率，重点讲验证方法和真实试点。"],
            ["语音链路", "海康本地主线最稳，DS-IPC-K34H-LT 适合作为主测试型号。", "实景展示优先选已验证链路，不建议现场切多品牌。"],
            ["品牌边界", "多品牌全面兼容尚未完全收敛。", "先做海康/海康兼容示范，再规划扩展路线。"],
            ["安全责任", "项目不应被宣传为替代既有困人应急系统。", "必须保留人工值守、紧急呼叫和物业应急流程口径。"],
        ],
        widths_cm=[3.4, 6.4, 7.0],
    )
    add_note(
        doc,
        "最大风险",
        "如果在参赛材料中把项目讲成“自动救援系统”或“完全替代人工的生命安全系统”，短期也许更吸引眼球，但一旦进入实景测试或专家质询，反而容易因边界不清被扣分。建议真实、克制、强调落地价值。",
    )


def add_names(doc: Document) -> None:
    add_heading(doc, "七、建议的参赛题目与申报口径")
    add_bullets(
        doc,
        [
            "推荐题目 1：中海物业 AI+电梯场景辅助预警与服务闭环平台",
            "推荐题目 2：中海物业基于视频分析的电梯风险辅助治理创新应用",
            "推荐题目 3：面向存量社区的 AI 电梯安全辅助预警与处置闭环方案",
        ]
    )
    add_paragraph(
        doc,
        "其中，推荐题目 1 最均衡，既能体现 AI、物业、电梯场景，也能把“预警+闭环”两个最重要的竞争点讲清楚。对领导汇报和对外申报时，都建议统一主标题，减少材料口径分散。"
    )


def add_requests(doc: Document) -> None:
    add_heading(doc, "八、建议向领导申请的事项")
    add_numbered(
        doc,
        [
            "同意以中海物业名义报名参加第二届 AI+物业场景应用推广创新大赛。",
            "同意将本项目定位为“AI+电梯场景辅助预警与服务闭环平台”进行统一包装和对外申报。",
            "协调 1 个可控现场或试点点位，补充形成更完整的演示视频、实景测试脚本和案例照片。",
            "协调业务、技术和品牌宣传人员共同完善项目 BP、3 分钟讲解稿和比赛答辩材料。",
            "如有条件，建议同步规划后续内部试点申请，把比赛展示和业务落地结合起来，提升参赛转化价值。",
        ]
    )


def add_summary(doc: Document) -> None:
    add_heading(doc, "九、结论")
    add_paragraph(
        doc,
        "综合判断，建议中海物业以应用方身份参赛。本项目在赛事主题、场景类别和评审维度上都具有较高匹配度；当前系统已具备电梯视频辅助预警、语音提示、证据留存、工单闭环和现场验收支撑等较完整能力，具备形成“可路演、可演示、可试点”的基础。"
    )
    add_paragraph(
        doc,
        "最优策略不是把项目包装成一个夸大的“安全黑科技”，而是把它讲成中海物业基于真实场景需求，利用 AI 能力提升电梯风险治理和服务闭环效率的创新应用。这样的申报方式更真实、更能通过专家质询，也更利于后续在公司内部争取试点资源和推广空间。",
        bold=True,
    )


def build_document() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    set_document_layout(doc)
    add_cover(doc)
    add_competition_analysis(doc)
    add_positioning(doc)
    add_function_modules(doc)
    doc.add_page_break()
    add_advantages(doc)
    add_competition_story(doc)
    add_risks(doc)
    add_names(doc)
    add_requests(doc)
    add_summary(doc)
    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


def main() -> int:
    output = build_document()
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
