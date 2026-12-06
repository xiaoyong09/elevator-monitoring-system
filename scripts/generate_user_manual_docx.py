from __future__ import annotations

from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "doc"
OUTPUT_PATH = OUTPUT_DIR / "电梯监控系统-系统使用操作说明书.docx"


def set_page_layout(doc: Document):
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.3)
    section.bottom_margin = Cm(2.0)


def set_default_style(doc: Document):
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)

    for style_name, size in [("Title", 22), ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11.5)]:
        style = doc.styles[style_name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True


def add_page_number(paragraph):
    run = paragraph.add_run()
    fld_char_begin = OxmlElement("w:fldChar")
    fld_char_begin.set(qn("w:fldCharType"), "begin")

    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = "PAGE"

    fld_char_separate = OxmlElement("w:fldChar")
    fld_char_separate.set(qn("w:fldCharType"), "separate")

    text_elem = OxmlElement("w:t")
    text_elem.text = "1"

    fld_char_end = OxmlElement("w:fldChar")
    fld_char_end.set(qn("w:fldCharType"), "end")

    run._r.append(fld_char_begin)
    run._r.append(instr_text)
    run._r.append(fld_char_separate)
    run._r.append(text_elem)
    run._r.append(fld_char_end)


def configure_header_footer(doc: Document):
    section = doc.sections[0]

    header = section.header
    header_para = header.paragraphs[0]
    header_para.clear()
    header_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header_para.add_run("电梯监控系统｜系统使用操作说明书")
    header_run.font.name = "Microsoft YaHei"
    header_run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    header_run.font.size = Pt(9)

    footer = section.footer
    footer_para = footer.paragraphs[0]
    footer_para.clear()
    footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_run = footer_para.add_run("第 ")
    footer_run.font.name = "Microsoft YaHei"
    footer_run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    footer_run.font.size = Pt(9)
    add_page_number(footer_para)
    footer_tail = footer_para.add_run(" 页")
    footer_tail.font.name = "Microsoft YaHei"
    footer_tail._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    footer_tail.font.size = Pt(9)


def add_title_page(doc: Document):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.space_after = Pt(0)
    run = p.add_run("电梯监控系统\n系统使用操作说明书")
    run.bold = True
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(24)

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p2.space_before = Pt(18)
    p2.add_run("适用版本：当前交付版（绿色版 / 安装包版）\n").font.size = Pt(12)
    p2.add_run(f"生成日期：{datetime.now():%Y-%m-%d}\n").font.size = Pt(12)
    p2.add_run("文档用途：现场部署、系统培训、值守操作、调试联调、验收留档").font.size = Pt(12)

    info_table = doc.add_table(rows=4, cols=2)
    info_table.style = "Table Grid"
    info_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    rows = [
        ("适用对象", "实施工程师、值班员、运维人员、现场联调人员"),
        ("适用版本", "绿色版 / 安装包版"),
        ("适用环境", "Windows 10 / 11 x64"),
        ("系统定位", "辅助预警与联调验证系统，不替代人工应急系统"),
    ]
    for row, values in zip(info_table.rows, rows):
        row.cells[0].text = values[0]
        row.cells[1].text = values[1]
        row.cells[0].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        row.cells[1].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    note = doc.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note.space_before = Pt(24)
    note_run = note.add_run("定位提醒：当前版本属于辅助预警与联调验证系统，不替代人工应急系统。")
    note_run.bold = True
    note_run.font.size = Pt(11)

    doc.add_page_break()


def add_toc_paragraph(paragraph):
    run = paragraph.add_run()
    fld_char_begin = OxmlElement("w:fldChar")
    fld_char_begin.set(qn("w:fldCharType"), "begin")

    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = 'TOC \\o "1-3" \\h \\z \\u'

    fld_char_separate = OxmlElement("w:fldChar")
    fld_char_separate.set(qn("w:fldCharType"), "separate")

    fld_char_end = OxmlElement("w:fldChar")
    fld_char_end.set(qn("w:fldCharType"), "end")

    run._r.append(fld_char_begin)
    run._r.append(instr_text)
    run._r.append(fld_char_separate)
    run._r.append(fld_char_end)


def add_bullets(doc: Document, items: list[str]):
    for item in items:
        doc.add_paragraph(item, style="List Bullet")


def add_numbered(doc: Document, items: list[str]):
    for item in items:
        doc.add_paragraph(item, style="List Number")


def add_table(doc: Document, rows: list[list[str]], widths: list[Cm] | None = None):
    table = doc.add_table(rows=1, cols=len(rows[0]))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    hdr_cells = table.rows[0].cells
    for idx, value in enumerate(rows[0]):
        hdr_cells[idx].text = value
        hdr_cells[idx].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    for row in rows[1:]:
        row_cells = table.add_row().cells
        for idx, value in enumerate(row):
            row_cells[idx].text = value
            row_cells[idx].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if widths:
        for row in table.rows:
            for idx, width in enumerate(widths):
                row.cells[idx].width = width
    return table


def add_screenshot(doc: Document, title: str, image_path: Path, width_cm: float = 15.5):
    doc.add_paragraph(title, style="Heading 3")
    if image_path.exists():
        doc.add_picture(str(image_path), width=Cm(width_cm))
        last = doc.paragraphs[-1]
        last.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap = doc.add_paragraph(f"图：{title}")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        doc.add_paragraph(f"截图缺失：{image_path.name}")


def add_runbook_content(doc: Document):
    doc.add_paragraph("目录", style="Heading 1")
    toc = doc.add_paragraph()
    add_toc_paragraph(toc)

    doc.add_paragraph("一、文档说明", style="Heading 1")
    doc.add_paragraph(
        "本说明书用于指导现场实施、值守人员和调试工程师完成系统部署、摄像机接入、"
        "报警区域设置、困人/挡门参数调试、语音功能调试、报警处置和故障排查。"
    )
    add_bullets(
        doc,
        [
            "适用对象：实施工程师、值班员、售后运维人员、现场联调人员。",
            "适用环境：Windows 10 / 11 x64，支持绿色版和安装包版。",
            "系统定位：辅助预警与联调验证，不替代人工应急系统。",
        ],
    )

    doc.add_paragraph("二、系统组成与工作原理", style="Heading 1")
    doc.add_paragraph(
        "系统由本地服务端、浏览器操作界面、摄像机 RTSP 视频流、SQLite 本地数据、"
        "语音模块和报警处理流程组成。后台负责视频分析、状态机判断、诊断与报警，"
        "前端负责电梯管理、参数配置、报警处置和现场留档。"
    )
    add_bullets(
        doc,
        [
            "门状态判断：通过门缝 ROI 的方差变化估计开门/关门。",
            "运行状态判断：通过光流和帧差估计电梯是否在运动。",
            "人员/困人相关判断：结合检测区与状态机做疑似困人预警。",
            "挡门报警：门开启超过阈值时触发挡门报警与语音提示。",
            "诊断能力：支持导出抓拍、JSON 诊断、留档模板和现场摘要。",
        ],
    )

    doc.add_paragraph("三、软件版本选择与安装", style="Heading 1")
    add_table(
        doc,
        [
            ["版本", "适用场景", "使用方式"],
            ["绿色版", "临时部署、联调试跑", "解压后双击 ElevatorMonitor.exe"],
            ["安装包版", "现场正式装机、交付使用", "运行 setup.exe 安装到用户目录"],
        ],
        widths=[Cm(3), Cm(6), Cm(7)],
    )
    doc.add_paragraph("推荐规则：联调优先绿色版，现场正式发放优先安装包版。")

    doc.add_paragraph("四、首次启动与基础检查", style="Heading 1")
    add_numbered(
        doc,
        [
            "双击程序启动后，等待浏览器自动打开系统首页。",
            "若浏览器未自动打开，请查看控制台提示的本地访问地址。",
            "访问首页后先检查顶部状态和左侧菜单是否显示完整。",
            "访问 /health，确认数据库、报警、语音、电梯服务均为 true。",
            "进入“电梯管理”，确认列表页可打开且不白屏。",
        ],
    )
    add_table(
        doc,
        [
            ["检查项", "目标结果"],
            ["首页", "可访问，无白屏"],
            ["/health", "返回 healthy JSON"],
            ["电梯管理", "列表可打开"],
            ["报警记录", "页面可打开"],
            ["系统设置", "配置页可打开"],
        ],
        widths=[Cm(5), Cm(11)],
    )

    doc.add_paragraph("五、电梯与摄像机接入", style="Heading 1")
    doc.add_paragraph("操作路径：监控大屏 → 电梯管理 → 新增电梯。")
    add_numbered(
        doc,
        [
            "填写电梯名称、位置、楼栋、楼层。",
            "填写摄像机 IP、端口、RTSP 地址。",
            "确认是否支持语音播报。",
            "保存后返回列表，确认新增记录可见。",
            "进入电梯详情页，准备后续启动监控与调试。",
        ],
    )
    doc.add_paragraph(
        "建议现场先用 VLC 或厂家工具验证 RTSP 地址能播放，再录入系统，"
        "这样能明显减少启动监控失败的排查时间。"
    )

    doc.add_paragraph("六、监控启动、抓拍与现场诊断", style="Heading 1")
    add_numbered(
        doc,
        [
            "进入电梯详情页，点击“启动监控”。",
            "观察实时视频区域是否出现画面。",
            "点击“刷新诊断”，查看当前监控状态、视频连接、最新画面、last_error、读帧失败次数和 FPS。",
            "点击“下载抓拍”，验证当前画面是否可导出。",
            "如失败，先保留 diagnostics，再检查网络、RTSP、码流和 read_failures。",
        ],
    )
    add_bullets(
        doc,
        [
            "若提示“监控未启动”，先确认 RTSP 地址已保存，再重新启动监控。",
            "若提示“RTSP 连接失败”，优先核对地址、用户名密码、通道号和现场网络。",
            "若提示“暂无可用画面”，重点查看 latest_frame_available 和 read_failures。",
        ],
    )

    doc.add_paragraph("七、报警区域（ROI）设置说明", style="Heading 1")
    doc.add_paragraph(
        "ROI 是本系统最关键的配置项之一。ROI 设置不合理，会直接导致误报、漏报或校准失败。"
        "参数配置页提供三类 ROI：门缝检测区、屏蔽区、人员检测区。"
    )

    doc.add_paragraph("7.1 门缝检测区", style="Heading 2")
    add_bullets(
        doc,
        [
            "用途：判断电梯门是开启还是关闭。",
            "建议覆盖门缝或门边缘最稳定、最能反映开合变化的区域。",
            "避免把大面积轿厢反光、广告屏和高亮区域包含进来。",
        ],
    )

    doc.add_paragraph("7.2 屏蔽区", style="Heading 2")
    add_bullets(
        doc,
        [
            "用途：排除广告屏、镜面反射、灯箱、固定噪声区域对运动检测的干扰。",
            "应优先覆盖会持续闪烁或高变化的区域。",
            "若屏蔽区过大，会降低有效检测面积，导致检测能力下降。",
        ],
    )

    doc.add_paragraph("7.3 人员检测区", style="Heading 2")
    add_bullets(
        doc,
        [
            "用途：作为疑似困人判断的重要区域。",
            "建议覆盖乘客正常站立的主要区域。",
            "不要只画到门口，也不要把轿厢外无关区域纳入其中。",
        ],
    )

    doc.add_paragraph("7.4 ROI 设置步骤", style="Heading 2")
    add_numbered(
        doc,
        [
            "进入“参数配置”页面。",
            "点击对应按钮开始绘制门缝区、屏蔽区、检测区。",
            "在抓拍画面上点击拖动鼠标绘制矩形区域。",
            "绘制完成后点击“保存配置”。",
            "刷新页面，再次进入参数配置确认 ROI 仍然存在。",
            "必要时重启监控，再检查 ROI 是否继续生效。",
        ],
    )

    doc.add_paragraph("八、困人报警参数与调试说明", style="Heading 1")
    add_table(
        doc,
        [
            ["参数", "作用", "调试建议"],
            ["困人报警阈值", "门关且静止超过该时长后触发困人报警", "试点阶段建议从较长时间起调，逐步降低"],
            ["提示音时间", "正式报警前的提示语音时间点", "应明显早于困人报警阈值"],
            ["关门稳定时间", "门关闭后延迟多长时间再认为状态稳定", "现场光照变化大时可适当增加"],
            ["连续帧确认数", "连续多少帧一致才确认状态", "误报多时增加，反应慢时减少"],
        ],
        widths=[Cm(4), Cm(6), Cm(6)],
    )
    doc.add_paragraph(
        "调试原则：先保证门状态判断稳定，再调运行状态，再调困人阈值。"
        "如果还没有真实样本，不要为了追求灵敏度把阈值调得过低。"
    )

    doc.add_paragraph("九、挡门报警与语音设置调试说明", style="Heading 1")
    add_table(
        doc,
        [
            ["参数/项", "说明", "调试建议"],
            ["挡门超时", "门开启超过该时长后触发挡门报警", "根据现场门机特性和实际通行时长调整"],
            ["启用语音播报", "是否允许语音提醒工作", "交付现场建议先开启后验证音量"],
            ["TTS 引擎", "本地或在线语音引擎选择", "稳定性优先时建议优先本地引擎"],
            ["音量", "语音输出大小", "以轿厢现场可辨识、不刺耳为准"],
        ],
        widths=[Cm(4), Cm(6), Cm(6)],
    )
    add_numbered(
        doc,
        [
            "进入“系统设置” → “报警配置”，确认启用语音播报。",
            "进入“语音配置”，确认 TTS 是否启用、引擎类型和音量。",
            "点击“测试语音”，先确认当前设备能发声。",
            "进入电梯参数配置，设置合适的挡门超时。",
            "现场模拟门长时间开启场景，观察是否触发挡门报警和语音提醒。",
        ],
    )
    add_bullets(
        doc,
        [
            "若语音按钮可点但无声，优先检查 Windows 音频输出设备和系统静音状态。",
            "若在线语音不可用，优先切换本地语音引擎或先关闭 TTS 保证主流程运行。",
            "语音失败不应阻塞监控和报警主功能。",
        ],
    )

    doc.add_paragraph("十、系统设置与安全配置", style="Heading 1")
    add_bullets(
        doc,
        [
            "基础配置：服务器地址、端口、调试模式、日志级别。",
            "安全配置：是否启用写操作保护、本地操作令牌。",
            "报警配置：启用语音播报、消息推送、报警冷却时间、默认报警阈值。",
            "公众号推送：公众号配置状态、模板 ID、测试消息验证。",
            "语音配置：启用 TTS、语音引擎、音量、测试语音。",
            "检测阈值：默认门方差、默认光流阈值、默认关门稳定时间。",
        ],
    )
    doc.add_paragraph(
        "如果启用了写操作保护，新增、修改、删除、启动监控、校准、报警处理等写操作都需要正确的操作令牌。"
    )

    doc.add_paragraph("10.1 责任人管理与绑定", style="Heading 2")
    doc.add_paragraph(
        "系统现已支持责任人管理。实施人员可以在“责任人管理”页面中维护姓名、手机号、"
        "微信 OpenID、启用状态和备注信息，然后在“电梯管理”页面将某台电梯绑定给指定责任人。"
    )
    add_numbered(
        doc,
        [
            "进入“责任人管理”页面，新增或编辑责任人信息。",
            "至少填写责任人姓名；如需公众号推送，必须填写微信 OpenID。",
            "进入“电梯管理”页面，点击“绑定负责人”。",
            "为目标电梯选择责任人并保存。",
            "保存后，后续该电梯新产生的报警工单将自动关联此责任人。",
        ],
    )
    add_bullets(
        doc,
        [
            "责任人用于工单派发，不等同于完整用户系统。",
            "同一责任人可绑定多台电梯，便于统一值守与通知。",
            "如果责任人未填写 OpenID，工单仍会生成，但公众号推送会记录失败原因。",
        ],
    )

    doc.add_paragraph("10.2 工单管理", style="Heading 2")
    doc.add_paragraph(
        "当前版本在困人报警和挡门报警触发后，会自动生成内部工单。"
        "工单与报警、电梯、责任人、截图证据和微信推送状态进行关联。"
    )
    add_numbered(
        doc,
        [
            "进入“工单管理”页面查看当前工单列表。",
            "列表中重点查看：工单编号、类型、电梯、责任人、工单状态、推送状态、失败原因。",
            "点击“详情”可查看某条工单的详细信息。",
            "如需回看报警来源，可在工单页或报警详情页相互跳转。",
        ],
    )
    add_bullets(
        doc,
        [
            "工单状态用于表示派发和处理进度，例如待派发、已通知、处理中、已解决。",
            "推送状态用于表示公众号通知是否已尝试发送，以及发送是否成功。",
            "即使公众号通知失败，工单本身仍会保留，不会影响报警和工单主流程。",
        ],
    )

    doc.add_paragraph("10.3 公众号首次配置与验证", style="Heading 2")
    doc.add_paragraph(
        "系统已增加公众号首次启动引导能力。若系统检测到公众号推送未配置或尚未验证，"
        "首页会显示提醒卡片，引导实施人员进入“系统设置 → 公众号推送”完成配置。"
    )
    add_numbered(
        doc,
        [
            "进入“系统设置”页面，切换到“公众号推送”页签。",
            "观察页面顶部状态卡，确认当前属于“未配置”“已配置未验证”还是“最近验证失败”。",
            "按要求填写 AppID、AppSecret、困人模板 ID、挡门模板 ID。",
            "保存配置后，再选择一个已绑定 OpenID 的责任人发送测试消息。",
            "如果测试消息成功，说明公众号模板消息链路可用；如果失败，请根据错误原因继续排查。",
        ],
    )
    add_bullets(
        doc,
        [
            "“已配置”只表示字段已填写，不代表一定能成功推送。",
            "“已验证”表示至少成功完成过一次测试消息发送。",
            "若状态卡显示缺失字段、OpenID 就绪人数为 0，或验证错误不为空，应先解决这些问题再进行现场派发。",
        ],
    )

    doc.add_paragraph("十一、现场诊断、留档与调试建议", style="Heading 1")
    add_numbered(
        doc,
        [
            "出现异常时，优先在电梯详情页点击“刷新诊断”。",
            "使用“复制摘要”快速记录当前状态。",
            "使用“复制留档模板”整理现场问题记录。",
            "使用“导出 JSON”保留完整 diagnostics 数据。",
            "使用“下载抓拍”保留失败或成功时的实时画面证据。",
        ],
    )
    add_bullets(
        doc,
        [
            "每次 RTSP 联调至少保留 smoke 报告、关键页面截图、抓拍图和 diagnostics 输出。",
            "失败时先留档再重试，避免复现条件丢失。",
            "建议以“站点 + 日期”命名目录统一收口。"
        ],
    )

    doc.add_paragraph("11.1 报警截图证据查看与下载", style="Heading 2")
    doc.add_paragraph(
        "当前版本已支持在困人报警和挡门报警触发时自动抓取一张当前监控画面，"
        "并把该图片作为报警证据与报警记录绑定。值守人员可直接在“报警记录”页面查看该证据状态。"
    )
    add_numbered(
        doc,
        [
            "进入“报警记录”页面，查看某条报警的“报警证据”列。",
            "若显示“查看截图”，表示系统已成功保存报警截图。",
            "点击报警“详情”，在弹窗中查看证据预览。",
            "在详情弹窗中点击“下载截图”，可将该报警对应的 JPG 保存到本机。",
            "点击“新窗口查看”，可在浏览器中单独打开原图。",
        ],
    )
    add_bullets(
        doc,
        [
            "若列表中显示“截图失败”，说明报警仍已创建，但截图在触发时未保存成功。",
            "失败原因会显示在报警详情中，用于辅助排查监控画面、帧可用性或文件落地问题。",
            "自动截图属于报警证据增强能力，不影响报警主流程本身的创建和处置。",
        ],
    )

    doc.add_paragraph("十二、常见问题排查", style="Heading 1")
    add_table(
        doc,
        [
            ["问题", "常见原因", "建议处理"],
            ["RTSP 无法连接", "地址错误、账号密码错误、网络不通", "先用 VLC 验证地址，再检查网络和 ACL"],
            ["能启动但无画面", "码流过高、解码失败、掉帧", "查看 diagnostics，优先尝试子码流或降低码率"],
            ["抓拍失败", "监控未启动或暂无可用帧", "先刷新诊断，再检查 last_error 和 latest_frame_available"],
            ["校准失败", "无稳定画面、ROI 不合理、采样不足", "先保证画面稳定，再检查 ROI 和实时采样"],
            ["语音不工作", "音频设备异常、TTS 不可用、系统静音", "先测试语音，再检查系统输出设备和引擎设置"],
        ],
        widths=[Cm(4), Cm(6), Cm(6)],
    )

    doc.add_paragraph("十三、最小验收标准", style="Heading 1")
    add_bullets(
        doc,
        [
            "系统能正常启动，首页和健康检查可访问。",
            "至少 1 路真实 RTSP 可稳定接入。",
            "监控启动成功，抓拍可返回实时画面。",
            "门缝 ROI、屏蔽区、人员检测区已保存并能复现。",
            "自动校准至少成功执行 1 次并有记录。",
            "挡门报警和语音提醒已完成现场验证。",
            "报警记录中可查看至少 1 条自动保存的报警截图，或能明确看到截图失败原因。",
            "至少 1 台电梯已绑定责任人，且工单能正常自动生成。",
            "如启用公众号推送，至少完成 1 次测试消息验证，或明确记录失败原因。",
            "diagnostics、截图、抓拍、smoke 报告和测试记录已归档。",
        ],
    )

    doc.add_paragraph("附录 A：关键页面示意", style="Heading 1")
    screenshot_dir = ROOT / "output" / "playwright"
    add_screenshot(doc, "系统首页（安装版运行效果）", screenshot_dir / "installed-home.png", width_cm=15.5)
    add_screenshot(doc, "电梯管理页面", screenshot_dir / "elevators-viewport.png", width_cm=15.5)
    add_screenshot(doc, "首页/监控大屏基础布局", screenshot_dir / "home-viewport.png", width_cm=15.5)

    doc.add_paragraph("附录 B：现场执行建议", style="Heading 1")
    doc.add_paragraph(
        "现场实施时，建议同时携带本系统的“最终交付说明”、"
        "RTSP 联调运行手册、试点验收检查清单和测试记录表。"
    )
    add_bullets(
        doc,
        [
            "先完成环境检查和系统启动，再接入真实摄像机。",
            "先做 ROI 和抓拍，再做校准和语音。",
            "任何异常都优先保留证据，再进入下一轮重试。",
            "所有输出均应被视为辅助预警，不替代人工应急。"
        ],
    )


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    set_page_layout(doc)
    set_default_style(doc)
    configure_header_footer(doc)
    add_title_page(doc)
    add_runbook_content(doc)
    doc.save(OUTPUT_PATH)
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
