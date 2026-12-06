from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Mm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "doc" / "alarm_logic_flowcharts"
FINAL_DOC = ROOT / "output" / "doc" / "电梯监控系统-困人挡门异常开关门逻辑分析流程图.docx"
DOCS_COPY = ROOT / "docs" / FINAL_DOC.name

FONT_REGULAR = r"C:\Windows\Fonts\Noto Sans SC (TrueType).otf"
FONT_BOLD = r"C:\Windows\Fonts\Noto Sans SC Bold (TrueType).otf"

W, H = 3200, 2000
INK = "#17324D"
MUTED = "#5B7085"
BLUE_FILL = "#E6F0FA"
BLUE_LINE = "#2E75B6"
YELLOW_FILL = "#FFF4D6"
YELLOW_LINE = "#B48A16"
ORANGE_FILL = "#FCE8D5"
ORANGE_LINE = "#C96A1B"
RED_FILL = "#FDE2E2"
RED_LINE = "#B42318"
PURPLE_FILL = "#EEE5FA"
PURPLE_LINE = "#7452A6"
GREEN_FILL = "#E4F4EA"
GREEN_LINE = "#2F855A"
GRAY_FILL = "#F1F4F6"
GRAY_LINE = "#718096"


@dataclass(frozen=True)
class Node:
    key: str
    kind: str
    x: int
    y: int
    w: int
    h: int
    text: str


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD if bold else FONT_REGULAR
    return ImageFont.truetype(path, size=size)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for raw in str(text).split("\n"):
        if not raw:
            lines.append("")
            continue
        current = ""
        for char in raw:
            candidate = current + char
            if current and draw.textlength(candidate, font=fnt) > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        if current:
            lines.append(current)
    return lines or [""]


def centered_text(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], text: str, *, size: int = 32, bold: bool = False, fill: str = INK) -> None:
    x1, y1, x2, y2 = box
    fnt = font(size, bold)
    lines = wrap_text(draw, text, fnt, max(40, x2 - x1 - 42))
    spacing = max(6, size // 5)
    heights = [draw.textbbox((0, 0), line, font=fnt)[3] - draw.textbbox((0, 0), line, font=fnt)[1] for line in lines]
    total = sum(heights) + spacing * max(0, len(lines) - 1)
    cy = (y1 + y2 - total) / 2
    for line, line_h in zip(lines, heights):
        width = draw.textlength(line, font=fnt)
        draw.text(((x1 + x2 - width) / 2, cy), line, font=fnt, fill=fill)
        cy += line_h + spacing


def palette(kind: str) -> tuple[str, str]:
    return {
        "start": (GREEN_FILL, GREEN_LINE),
        "process": (BLUE_FILL, BLUE_LINE),
        "decision": (YELLOW_FILL, YELLOW_LINE),
        "pause": (ORANGE_FILL, ORANGE_LINE),
        "alarm": (RED_FILL, RED_LINE),
        "evidence": (PURPLE_FILL, PURPLE_LINE),
        "neutral": (GRAY_FILL, GRAY_LINE),
        "connector": ("#FFFFFF", GRAY_LINE),
    }.get(kind, (BLUE_FILL, BLUE_LINE))


def draw_node(draw: ImageDraw.ImageDraw, node: Node) -> None:
    fill, outline = palette(node.kind)
    x1, y1, x2, y2 = node.x, node.y, node.x + node.w, node.y + node.h
    if node.kind == "connector":
        draw.rounded_rectangle((x1, y1, x2, y2), radius=24, fill=fill, outline=outline, width=4)
        centered_text(draw, (x1 + 3, y1 + 3, x2 - 3, y2 - 3), node.text, size=19, bold=True)
        return
    if node.kind == "decision":
        points = [(node.x + node.w // 2, y1), (x2, node.y + node.h // 2), (node.x + node.w // 2, y2), (x1, node.y + node.h // 2)]
        draw.polygon(points, fill=fill, outline=outline)
        draw.line(points + [points[0]], fill=outline, width=4, joint="curve")
        centered_text(draw, (x1 + 30, y1 + 24, x2 - 30, y2 - 24), node.text, size=29, bold=True)
        return
    radius = 38 if node.kind == "start" else 18
    draw.rounded_rectangle((x1, y1, x2, y2), radius=radius, fill=fill, outline=outline, width=4)
    centered_text(draw, (x1, y1, x2, y2), node.text, size=31 if node.kind != "alarm" else 32, bold=node.kind in {"start", "alarm"})


def anchor(node: Node, side: str) -> tuple[int, int]:
    if side == "top":
        return node.x + node.w // 2, node.y
    if side == "bottom":
        return node.x + node.w // 2, node.y + node.h
    if side == "left":
        return node.x, node.y + node.h // 2
    return node.x + node.w, node.y + node.h // 2


def arrow(draw: ImageDraw.ImageDraw, points: Sequence[tuple[int, int]], label: str = "", *, label_offset: tuple[int, int] = (0, 0), color: str = INK) -> None:
    if len(points) < 2:
        return
    # Flowchart connectors are intentionally orthogonal.  Keeping every
    # segment horizontal or vertical makes the direction unambiguous when
    # the figure is inserted into a paper at reduced size.
    orthogonal: list[tuple[int, int]] = [points[0]]
    for x, y in points[1:]:
        px, py = orthogonal[-1]
        if x != px and y != py:
            orthogonal.append((x, py))
        orthogonal.append((x, y))
    points = orthogonal
    draw.line(points, fill=color, width=5, joint="curve")
    (x1, y1), (x2, y2) = points[-2], points[-1]
    dx, dy = x2 - x1, y2 - y1
    length = max(1.0, (dx * dx + dy * dy) ** 0.5)
    ux, uy = dx / length, dy / length
    size = 18
    base_x, base_y = x2 - ux * size * 1.7, y2 - uy * size * 1.7
    perp_x, perp_y = -uy, ux
    draw.polygon(
        [(x2, y2), (base_x + perp_x * size, base_y + perp_y * size), (base_x - perp_x * size, base_y - perp_y * size)],
        fill=color,
    )
    if label:
        # Put labels on the first connector segment unless an explicit offset
        # is supplied.  The white label plate keeps text readable at crossings.
        lx = (x1 + x2) // 2 + label_offset[0]
        ly = (y1 + y2) // 2 + label_offset[1]
        fnt = font(25, True)
        bbox = draw.textbbox((lx, ly), label, font=fnt)
        pad = 7
        draw.rounded_rectangle((bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad), radius=7, fill="#FFFFFF", outline="#D6DEE6", width=2)
        draw.text((lx, ly), label, font=fnt, fill=MUTED)


def diagram_canvas(title: str, subtitle: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    draw.text((90, 44), title, font=font(48, True), fill=INK)
    draw.text((92, 112), subtitle, font=font(25), fill=MUTED)
    draw.line((90, 166, W - 90, 166), fill="#D9E2EA", width=3)
    return image, draw


def save_trap_diagram(path: Path) -> None:
    image, draw = diagram_canvas("困人报警逻辑分析判断", "核心原则：单帧不触发；证据失效暂停计时；闭门、静止和连续人员证据同时成立后才报警")
    nodes = {
        "start": Node("start", "start", 1300, 195, 600, 78, "开始｜采集视频帧"),
        "frame": Node("frame", "process", 1200, 305, 800, 88, "读取画面和时间戳，写入录像缓冲"),
        "health": Node("health", "decision", 1300, 425, 600, 145, "视频证据有效？\n画面新鲜、未冻结、非黑屏"),
        "pause": Node("pause", "pause", 120, 425, 850, 125, "标记为未知，暂停全部安全计时\n清空人员候选和占用共识"),
        "return_a": Node("return_a", "connector", 450, 585, 190, 58, "返回采样"),
        "door": Node("door", "process", 1200, 620, 800, 88, "分析门缝区域，输出门状态时序"),
        "door_ok": Node("door_ok", "decision", 1300, 745, 600, 145, "门已稳定关闭？\n其他门状态均不通过"),
        "door_reset": Node("door_reset", "pause", 120, 745, 850, 125, "困人计时清零或暂停\n等待新的稳定闭门证据"),
        "return_b": Node("return_b", "connector", 450, 900, 190, 58, "返回采样"),
        "baseline": Node("baseline", "process", 1200, 940, 800, 88, "验证空轿厢基准：有效开关门后稳定取样"),
        "base_ok": Node("base_ok", "decision", 1300, 1060, 600, 145, "空轿厢基准已验证？"),
        "base_wait": Node("base_wait", "pause", 2230, 1060, 850, 125, "占用状态标记为未知\n不计入人员证据"),
        "wait_base": Node("wait_base", "connector", 2510, 1225, 190, 58, "等待重建"),
        "occupancy": Node("occupancy", "process", 1200, 1255, 800, 100, "检测轿厢占用\n融合前景轮廓与人员复核；过期结果不延续"),
        "consensus": Node("consensus", "decision", 1300, 1390, 600, 145, "连续人员证据一致？\n单帧结果不触发"),
        "observe": Node("observe", "neutral", 120, 1390, 850, 125, "人员候选清零\n继续观察后续画面"),
        "return_c": Node("return_c", "connector", 450, 1555, 190, 58, "返回采样"),
        "duration": Node("duration", "decision", 1300, 1580, 600, 145, "困人条件持续达到阈值\n且报警冷却期已结束？"),
        "continue": Node("continue", "neutral", 2230, 1580, 850, 125, "继续积累连续证据\n暂不产生报警"),
        "return_d": Node("return_d", "connector", 2510, 1740, 190, 58, "返回采样"),
        "alarm": Node("alarm", "alarm", 1150, 1770, 900, 170, "困人报警成立\n语音安抚｜现场声光警示｜平台报警通知\n关联录像、轨迹、门状态和参数版本"),
    }
    for node in nodes.values():
        draw_node(draw, node)

    arrow(draw, [anchor(nodes["start"], "bottom"), anchor(nodes["frame"], "top")])
    arrow(draw, [anchor(nodes["frame"], "bottom"), anchor(nodes["health"], "top")])
    arrow(draw, [anchor(nodes["health"], "bottom"), anchor(nodes["door"], "top")], "是")
    arrow(draw, [anchor(nodes["health"], "left"), anchor(nodes["pause"], "right")], "否")
    arrow(draw, [anchor(nodes["pause"], "bottom"), (545, 570), anchor(nodes["return_a"], "top")], "恢复后")
    arrow(draw, [anchor(nodes["return_a"], "bottom"), (545, 270), (1100, 270), (1100, 349), anchor(nodes["frame"], "left")])
    arrow(draw, [anchor(nodes["door"], "bottom"), anchor(nodes["door_ok"], "top")])
    arrow(draw, [anchor(nodes["door_ok"], "bottom"), anchor(nodes["baseline"], "top")], "是")
    arrow(draw, [anchor(nodes["door_ok"], "left"), anchor(nodes["door_reset"], "right")], "否")
    arrow(draw, [anchor(nodes["door_reset"], "bottom"), (545, 885), anchor(nodes["return_b"], "top")])
    arrow(draw, [anchor(nodes["return_b"], "bottom"), (545, 900), (1030, 900), (1030, 664), anchor(nodes["door"], "left")])
    arrow(draw, [anchor(nodes["baseline"], "bottom"), anchor(nodes["base_ok"], "top")])
    arrow(draw, [anchor(nodes["base_ok"], "bottom"), anchor(nodes["occupancy"], "top")], "是")
    arrow(draw, [anchor(nodes["base_ok"], "right"), anchor(nodes["base_wait"], "left")], "否")
    arrow(draw, [anchor(nodes["base_wait"], "bottom"), (2655, 1210), anchor(nodes["wait_base"], "top")], "开关门后")
    arrow(draw, [anchor(nodes["wait_base"], "bottom"), (2605, 1320), (2080, 1320), (2080, 984), anchor(nodes["baseline"], "right")])
    arrow(draw, [anchor(nodes["occupancy"], "bottom"), anchor(nodes["consensus"], "top")])
    arrow(draw, [anchor(nodes["consensus"], "bottom"), anchor(nodes["duration"], "top")], "是")
    arrow(draw, [anchor(nodes["consensus"], "left"), anchor(nodes["observe"], "right")], "否")
    arrow(draw, [anchor(nodes["observe"], "bottom"), (545, 1540), anchor(nodes["return_c"], "top")])
    arrow(draw, [anchor(nodes["return_c"], "bottom"), (545, 1600), (1080, 1600), (1080, 1305), anchor(nodes["occupancy"], "left")])
    arrow(draw, [anchor(nodes["duration"], "bottom"), anchor(nodes["alarm"], "top")], "是")
    arrow(draw, [anchor(nodes["duration"], "right"), anchor(nodes["continue"], "left")], "否")
    arrow(draw, [anchor(nodes["continue"], "bottom"), (2605, 1710), anchor(nodes["return_d"], "top")])
    arrow(draw, [anchor(nodes["return_d"], "bottom"), (2605, 1840), (2080, 1840), (2080, 1305), anchor(nodes["occupancy"], "right")])
    draw.text((2180, 1948), "圆形连接符表示返回主采样循环，避免跨图回路线干扰主流程", font=font(23), fill=MUTED)
    image.save(path, dpi=(180, 180))


def save_block_diagram(path: Path) -> None:
    image, draw = diagram_canvas("挡门报警逻辑分析判断", "核心原则：开门持续时间不等于挡门；必须排除正常穿行并确认门口静止目标")
    nodes = {
        "start": Node("start", "start", 1300, 195, 600, 78, "开始｜采集视频帧"),
        "health": Node("health", "decision", 1300, 325, 600, 145, "视频和门状态证据有效？"),
        "pause": Node("pause", "pause", 120, 325, 850, 125, "暂停开门计时\n清除门口活动参考帧"),
        "return_a": Node("return_a", "connector", 450, 485, 190, 58, "恢复采样"),
        "open": Node("open", "decision", 1300, 535, 600, 145, "门已稳定打开？\n其他门状态均不计时"),
        "reset": Node("reset", "neutral", 120, 535, 850, 125, "重置开门计时\n等待完整开门证据"),
        "return_b": Node("return_b", "connector", 450, 695, 190, 58, "返回采样"),
        "timer": Node("timer", "process", 1200, 740, 800, 88, "累计门持续打开时间"),
        "threshold": Node("threshold", "decision", 1300, 870, 600, 145, "开门时间达到挡门阈值？"),
        "loop": Node("loop", "neutral", 2200, 870, 850, 125, "继续采样\n保持门口参考帧"),
        "return_c": Node("return_c", "connector", 2480, 1030, 190, 58, "返回采样"),
        "activity": Node("activity", "process", 1200, 1060, 800, 88, "分析门槛区域，计算活动比例和目标比例"),
        "cross": Node("cross", "decision", 1300, 1190, 600, 145, "检测到正常穿行？"),
        "suppress": Node("suppress", "pause", 120, 1190, 850, 125, "抑制报警\n安静计时清零，保留短暂流动宽限"),
        "return_d": Node("return_d", "connector", 450, 1350, 190, 58, "返回采样"),
        "static": Node("static", "decision", 1300, 1400, 600, 145, "门口存在静止目标？"),
        "no_target": Node("no_target", "neutral", 2200, 1400, 850, 125, "无静止目标，不报警\n继续观察门口"),
        "return_e": Node("return_e", "connector", 2480, 1560, 190, 58, "返回采样"),
        "quiet": Node("quiet", "decision", 1300, 1605, 600, 145, "静止目标持续时间\n达到安静确认阈值？"),
        "continue": Node("continue", "neutral", 120, 1605, 850, 125, "继续积累静止证据\n暂不产生报警"),
        "return_f": Node("return_f", "connector", 450, 1770, 190, 58, "返回采样"),
        "alarm": Node("alarm", "alarm", 1150, 1790, 900, 155, "挡门报警成立\n语音提示门口障碍｜现场声光警示｜平台报警通知\n关联门槛区域、录像和参数版本"),
    }
    for node in nodes.values():
        draw_node(draw, node)
    arrow(draw, [anchor(nodes["start"], "bottom"), anchor(nodes["health"], "top")])
    arrow(draw, [anchor(nodes["health"], "bottom"), anchor(nodes["open"], "top")], "是")
    arrow(draw, [anchor(nodes["health"], "left"), anchor(nodes["pause"], "right")], "否")
    arrow(draw, [anchor(nodes["pause"], "bottom"), (545, 470), anchor(nodes["return_a"], "top")])
    arrow(draw, [anchor(nodes["return_a"], "bottom"), (545, 270), (1300, 270), anchor(nodes["start"], "top")])
    arrow(draw, [anchor(nodes["open"], "bottom"), anchor(nodes["timer"], "top")], "是")
    arrow(draw, [anchor(nodes["open"], "left"), anchor(nodes["reset"], "right")], "否")
    arrow(draw, [anchor(nodes["reset"], "bottom"), (545, 680), anchor(nodes["return_b"], "top")])
    arrow(draw, [anchor(nodes["return_b"], "bottom"), (545, 725), (1030, 725), (1030, 784), anchor(nodes["timer"], "left")])
    arrow(draw, [anchor(nodes["timer"], "bottom"), anchor(nodes["threshold"], "top")])
    arrow(draw, [anchor(nodes["threshold"], "right"), anchor(nodes["loop"], "left")], "否")
    arrow(draw, [anchor(nodes["loop"], "bottom"), (2575, 1015), anchor(nodes["return_c"], "top")])
    arrow(draw, [anchor(nodes["return_c"], "bottom"), (2575, 1120), (2070, 1120), (2070, 784), anchor(nodes["timer"], "right")])
    arrow(draw, [anchor(nodes["threshold"], "bottom"), anchor(nodes["activity"], "top")], "是")
    arrow(draw, [anchor(nodes["activity"], "bottom"), anchor(nodes["cross"], "top")])
    arrow(draw, [anchor(nodes["cross"], "left"), anchor(nodes["suppress"], "right")], "是")
    arrow(draw, [anchor(nodes["suppress"], "bottom"), (545, 1335), anchor(nodes["return_d"], "top")])
    arrow(draw, [anchor(nodes["return_d"], "bottom"), (545, 1425), (1030, 1425), (1030, 784), anchor(nodes["timer"], "left")])
    arrow(draw, [anchor(nodes["cross"], "bottom"), anchor(nodes["static"], "top")], "否")
    arrow(draw, [anchor(nodes["static"], "bottom"), anchor(nodes["quiet"], "top")], "是")
    arrow(draw, [anchor(nodes["static"], "right"), anchor(nodes["no_target"], "left")], "否")
    arrow(draw, [anchor(nodes["no_target"], "bottom"), (2575, 1545), anchor(nodes["return_e"], "top")])
    arrow(draw, [anchor(nodes["return_e"], "bottom"), (2575, 1640), (2070, 1640), (2070, 1104), anchor(nodes["activity"], "right")])
    arrow(draw, [anchor(nodes["quiet"], "bottom"), anchor(nodes["alarm"], "top")], "是")
    arrow(draw, [anchor(nodes["quiet"], "left"), anchor(nodes["continue"], "right")], "否")
    arrow(draw, [anchor(nodes["continue"], "bottom"), (545, 1760), anchor(nodes["return_f"], "top")])
    arrow(draw, [anchor(nodes["return_f"], "bottom"), (545, 1835), (1080, 1835), (1080, 1104), anchor(nodes["activity"], "left")])
    draw.text((2180, 1950), "圆形连接符表示返回主采样循环；正常穿行和无静止目标均不报警", font=font(23), fill=MUTED)
    image.save(path, dpi=(180, 180))


def save_cycle_diagram(path: Path) -> None:
    image, draw = diagram_canvas("异常开关门报警逻辑分析判断", "核心原则：只统计完整开关门周期；阶段缺失、非法跳转或视频异常都会清空周期历史")
    nodes = {
        "start": Node("start", "start", 1300, 195, 600, 78, "开始｜采集门状态序列"),
        "valid": Node("valid", "decision", 1300, 325, 600, 145, "视频和门状态证据有效？"),
        "reset": Node("reset", "pause", 120, 325, 850, 125, "清空周期历史\n状态标记为未知，不计数"),
        "return_a": Node("return_a", "connector", 450, 485, 190, 58, "恢复采样"),
        "phase": Node("phase", "process", 1200, 535, 800, 90, "识别门阶段：开门中、已开门、关门中、已关门"),
        "open_seq": Node("open_seq", "decision", 1300, 665, 600, 145, "是否按完整顺序推进？\n开门中→已开门→关门中→已关门"),
        "illegal": Node("illegal", "pause", 2200, 665, 850, 125, "非法或不完整阶段\n重置阶段和重开次数"),
        "return_b": Node("return_b", "connector", 2480, 825, 190, 58, "等待新周期"),
        "complete": Node("complete", "process", 1200, 865, 800, 90, "到达“已关门”，记录一个完整开关门周期"),
        "window": Node("window", "process", 1200, 995, 800, 90, "放入滑动统计窗口，移除窗口外周期"),
        "count": Node("count", "decision", 1300, 1125, 600, 145, "窗口内周期数达到阈值？"),
        "continue": Node("continue", "neutral", 120, 1125, 850, 125, "继续采样\n等待下一个完整周期"),
        "return_c": Node("return_c", "connector", 450, 1285, 190, 58, "返回采样"),
        "cooldown": Node("cooldown", "decision", 1300, 1325, 600, 145, "报警冷却期已结束？"),
        "cooling": Node("cooling", "pause", 2200, 1325, 850, 125, "抑制重复报警\n保留统计但不重复触发"),
        "return_d": Node("return_d", "connector", 2480, 1485, 190, 58, "冷却后评估"),
        "alarm": Node("alarm", "alarm", 1150, 1555, 900, 180, "异常开关门报警成立\n语音提示乘客注意｜现场声光警示｜平台报警通知\n关联周期统计、门阶段、录像和参数版本"),
    }
    for node in nodes.values():
        draw_node(draw, node)
    arrow(draw, [anchor(nodes["start"], "bottom"), anchor(nodes["valid"], "top")])
    arrow(draw, [anchor(nodes["valid"], "bottom"), anchor(nodes["phase"], "top")], "是")
    arrow(draw, [anchor(nodes["valid"], "left"), anchor(nodes["reset"], "right")], "否")
    arrow(draw, [anchor(nodes["reset"], "bottom"), (545, 470), anchor(nodes["return_a"], "top")])
    arrow(draw, [anchor(nodes["return_a"], "bottom"), (545, 270), (1300, 270), anchor(nodes["start"], "top")])
    arrow(draw, [anchor(nodes["phase"], "bottom"), anchor(nodes["open_seq"], "top")])
    arrow(draw, [anchor(nodes["open_seq"], "right"), anchor(nodes["illegal"], "left")], "否")
    arrow(draw, [anchor(nodes["illegal"], "bottom"), (2575, 810), anchor(nodes["return_b"], "top")])
    arrow(draw, [anchor(nodes["return_b"], "bottom"), (2575, 900), (2070, 900), (2070, 589), anchor(nodes["phase"], "right")])
    arrow(draw, [anchor(nodes["open_seq"], "bottom"), anchor(nodes["complete"], "top")], "是：到达已关门")
    arrow(draw, [anchor(nodes["complete"], "bottom"), anchor(nodes["window"], "top")])
    arrow(draw, [anchor(nodes["window"], "bottom"), anchor(nodes["count"], "top")])
    arrow(draw, [anchor(nodes["count"], "left"), anchor(nodes["continue"], "right")], "否")
    arrow(draw, [anchor(nodes["continue"], "bottom"), (545, 1270), anchor(nodes["return_c"], "top")])
    arrow(draw, [anchor(nodes["return_c"], "bottom"), (545, 1340), (1080, 1340), (1080, 589), anchor(nodes["phase"], "left")])
    arrow(draw, [anchor(nodes["count"], "bottom"), anchor(nodes["cooldown"], "top")], "是")
    arrow(draw, [anchor(nodes["cooldown"], "right"), anchor(nodes["cooling"], "left")], "否")
    arrow(draw, [anchor(nodes["cooling"], "bottom"), (2575, 1470), anchor(nodes["return_d"], "top")])
    arrow(draw, [anchor(nodes["return_d"], "bottom"), (2575, 1560), (2070, 1560), (2070, 589), anchor(nodes["phase"], "right")])
    arrow(draw, [anchor(nodes["cooldown"], "bottom"), anchor(nodes["alarm"], "top")], "是")
    draw.text((1120, 1800), "说明：关门中→开门中只记录重开，不算完整周期；未知或视频异常会中断连续统计", font=font(24), fill=MUTED)
    image.save(path, dpi=(180, 180))


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.insert_element_before(
            shd,
            "w:noWrap",
            "w:tcMar",
            "w:textDirection",
            "w:tcFitText",
            "w:vAlign",
            "w:hideMark",
            "w:headers",
            "w:cellIns",
            "w:cellDel",
            "w:cellMerge",
            "w:tcPrChange",
        )
    shd.set(qn("w:fill"), fill.replace("#", ""))
    shd.set(qn("w:val"), "clear")


def set_cell_border(cell, color: str = "D6DEE6", size: str = "6") -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.insert_element_before(
            borders,
            "w:shd",
            "w:noWrap",
            "w:tcMar",
            "w:textDirection",
            "w:tcFitText",
            "w:vAlign",
            "w:hideMark",
            "w:headers",
            "w:cellIns",
            "w:cellDel",
            "w:cellMerge",
            "w:tcPrChange",
        )
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = "w:" + edge
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color.replace("#", ""))


def set_cell_margins(cell, top: int = 100, start: int = 140, bottom: int = 100, end: int = 140) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.insert_element_before(
            tc_mar,
            "w:textDirection",
            "w:tcFitText",
            "w:vAlign",
            "w:hideMark",
            "w:headers",
            "w:cellIns",
            "w:cellDel",
            "w:cellMerge",
            "w:tcPrChange",
        )
    for m, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn("w:" + m))
        if node is None:
            node = OxmlElement("w:" + m)
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_run_font(run, name: str = "Microsoft YaHei", size: float = 10.5, color: str = "17324D", bold: bool = False) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color.replace("#", ""))
    run.bold = bold


def add_text_paragraph(doc: Document, text: str, *, size: float = 10.5, color: str = "17324D", bold: bool = False, align=None, before: float = 0, after: float = 6, italic: bool = False):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    set_run_font(run, size=size, color=color, bold=bold)
    run.italic = italic
    return p


def add_label_paragraph(doc: Document, label: str, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.12
    r1 = p.add_run(label)
    set_run_font(r1, size=10.5, color="2E75B6", bold=True)
    r2 = p.add_run(text)
    set_run_font(r2, size=10.5, color="17324D")


def add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr)
    run._r.append(fld_char2)
    set_run_font(run, size=9, color="718096")


def set_repeat_table_header(row) -> None:
    """Repeat a table header when Word moves the remaining rows to a new page."""
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(OxmlElement("w:tblHeader"))


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Mm(297)
    section.page_height = Mm(210)
    section.top_margin = Mm(15)
    section.bottom_margin = Mm(14)
    section.left_margin = Mm(15)
    section.right_margin = Mm(15)
    section.header_distance = Mm(8)
    section.footer_distance = Mm(8)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(23, 50, 77)
    for style_name, size, color, before, after in (("Heading 1", 16, "2E75B6", 12, 7), ("Heading 2", 13, "1F4D78", 9, 5), ("Heading 3", 11.5, "1F4D78", 7, 4)):
        style = styles[style_name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    # python-docx writes only w:val on w:zoom; Word's schema also permits and
    # some validators require the explicit percentage attribute.
    zoom = doc.settings._element.find(qn("w:zoom"))
    if zoom is None:
        zoom = OxmlElement("w:zoom")
        doc.settings._element.insert(0, zoom)
    zoom.set(qn("w:percent"), "100")

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = header.add_run("电梯监控系统｜报警逻辑分析流程图")
    set_run_font(r, size=9, color="718096")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = footer.add_run("论文插图说明稿  |  第 ")
    set_run_font(r, size=9, color="718096")
    add_page_field(footer)
    r = footer.add_run(" 页")
    set_run_font(r, size=9, color="718096")


def add_figure_page(doc: Document, image_path: Path, number: int, title: str, description: str, notes: Sequence[tuple[str, str]]) -> None:
    doc.add_page_break()
    h = doc.add_paragraph(style="Heading 1")
    h.add_run(f"{number}  {title}")
    image_p = doc.add_paragraph()
    image_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    image_p.paragraph_format.space_after = Pt(3)
    image_p.add_run().add_picture(str(image_path), width=Inches(10.25))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(0)
    cap.paragraph_format.space_after = Pt(5)
    run = cap.add_run(f"图{number}  {title}")
    set_run_font(run, size=10.5, color="1F4D78", bold=True)
    add_text_paragraph(doc, description, size=9.6, color="5B7085", after=5)
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(1.35)
    table.columns[1].width = Inches(8.9)
    header = table.rows[0].cells
    set_repeat_table_header(table.rows[0])
    for idx, text in enumerate(("判定环节", "论文表述建议")):
        header[idx].width = table.columns[idx].width
        set_cell_shading(header[idx], "E8EEF5")
        set_cell_border(header[idx])
        set_cell_margins(header[idx])
        header[idx].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = header[idx].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text)
        set_run_font(r, size=9.5, color="1F4D78", bold=True)
    for label, text in notes:
        cells = table.add_row().cells
        for idx, value in enumerate((label, text)):
            cells[idx].width = table.columns[idx].width
            set_cell_border(cells[idx])
            set_cell_margins(cells[idx])
            cells[idx].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            p = cells[idx].paragraphs[0]
            r = p.add_run(value)
            set_run_font(r, size=9.2, color="17324D", bold=idx == 0)
            if idx == 0:
                set_cell_shading(cells[idx], "F4F7FA")


def add_legend_table(doc: Document) -> None:
    table = doc.add_table(rows=2, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    widths = [Inches(2.55)] * 4
    labels = [("开始/结束", GREEN_FILL, GREEN_LINE), ("处理/数据", BLUE_FILL, BLUE_LINE), ("判断分支", YELLOW_FILL, YELLOW_LINE), ("暂停/重置", ORANGE_FILL, ORANGE_LINE)]
    labels2 = [("报警输出", RED_FILL, RED_LINE), ("证据留存", PURPLE_FILL, PURPLE_LINE), ("继续采样", GRAY_FILL, GRAY_LINE), ("箭头旁文字", "FFFFFF", "718096")]
    for row_idx, row_labels in enumerate((labels, labels2)):
        for col_idx, (text, fill, line) in enumerate(row_labels):
            cell = table.rows[row_idx].cells[col_idx]
            cell.width = widths[col_idx]
            set_cell_shading(cell, fill)
            set_cell_border(cell, color=line)
            set_cell_margins(cell, top=130, bottom=130)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(text)
            set_run_font(r, size=9.5, color="17324D", bold=True)


def add_parameter_table(doc: Document) -> None:
    rows = [
        ("T_trap", "困人疑似持续时间阈值 suspect_threshold；仅在稳定闭门、静止和人员证据确认时累计"),
        ("T_block", "持续开门阈值 door_block_time；达到后仍须通过门槛 ROI 的静止目标确认"),
        ("T_quiet", "门口安静确认时间 door_block_quiet_time；用于排除穿行过程中的瞬时目标"),
        ("W_cycle / N_cycle", "异常开关门滑动窗口与完整周期数阈值；只统计 OPENING→OPEN→CLOSING→CLOSED"),
        ("T_AI", "AI 结果最大有效年龄 ai_result_max_age_seconds；过期结果只能显示为诊断信息"),
        ("ROI 与证据", "门缝 ROI、检测 ROI、门槛 ROI、空轿厢基准以及视频新鲜度共同决定证据是否有效"),
    ]
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(1.65)
    table.columns[1].width = Inches(8.6)
    for idx, text in enumerate(("符号/参数", "含义与使用约束")):
        cell = table.rows[0].cells[idx]
        cell.width = table.columns[idx].width
        set_cell_shading(cell, "E8EEF5")
        set_cell_border(cell)
        set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text)
        set_run_font(r, size=9.5, color="1F4D78", bold=True)
    set_repeat_table_header(table.rows[0])
    for label, text in rows:
        cells = table.add_row().cells
        for idx, value in enumerate((label, text)):
            cells[idx].width = table.columns[idx].width
            set_cell_border(cells[idx])
            set_cell_margins(cells[idx])
            p = cells[idx].paragraphs[0]
            r = p.add_run(value)
            set_run_font(r, size=9.1, color="17324D", bold=idx == 0)
            if idx == 0:
                set_cell_shading(cells[idx], "F4F7FA")


def build_doc() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    FINAL_DOC.parent.mkdir(parents=True, exist_ok=True)
    DOCS_COPY.parent.mkdir(parents=True, exist_ok=True)
    trap = OUTPUT_DIR / "figure-1-trap.png"
    block = OUTPUT_DIR / "figure-2-door-block.png"
    cycle = OUTPUT_DIR / "figure-3-door-cycle.png"
    save_trap_diagram(trap)
    save_block_diagram(block)
    save_cycle_diagram(cycle)

    doc = Document()
    configure_document(doc)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(34)
    title.paragraph_format.space_after = Pt(8)
    r = title.add_run("电梯监控系统")
    set_run_font(r, size=25, color="17324D", bold=True)
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(8)
    r = subtitle.add_run("困人、挡门、异常开关门逻辑分析判断流程图")
    set_run_font(r, size=19, color="2E75B6", bold=True)
    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.paragraph_format.space_after = Pt(24)
    r = meta.add_run(f"论文插图说明稿｜依据当前项目实现整理｜{date.today().isoformat()}")
    set_run_font(r, size=10, color="718096")

    callout = doc.add_table(rows=1, cols=1)
    callout.alignment = WD_TABLE_ALIGNMENT.CENTER
    callout.autofit = False
    cell = callout.cell(0, 0)
    cell.width = Inches(10.25)
    set_cell_shading(cell, "F4F7F9")
    set_cell_border(cell, color="B9C7D5", size="8")
    set_cell_margins(cell, top=180, bottom=180, start=220, end=220)
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = p.add_run("使用说明：")
    set_run_font(r, size=11, color="1F4D78", bold=True)
    r = p.add_run("三张流程图对应后端监控状态机的三类安全事件。图中“暂停/重置”分支是安全优先策略：视频异常、阶段不完整或证据不充分时，不把不确定信息升级为报警。")
    set_run_font(r, size=10.5, color="17324D")

    doc.add_heading("1 统一判定框架与图例", level=1)
    add_text_paragraph(doc, "三类事件均遵循“视频帧采集 → 证据有效性检查 → ROI 与时序特征提取 → 状态机确认 → 报警证据留存”的统一框架。困人强调人员持续证据，挡门强调门槛静止目标，异常开关门强调完整阶段周期。", after=7)
    add_legend_table(doc)
    add_text_paragraph(doc, "图中判断节点的“是/否”表示状态机分支；回到采样节点表示继续积累证据，不表示立即触发报警。", size=9.5, color="5B7085", after=8)
    add_parameter_table(doc)
    add_text_paragraph(doc, "实现对应模块：backend/core/elevator_monitor.py、backend/core/state_machine.py、backend/core/occupancy_detector.py、backend/core/door_detector.py、backend/core/evidence_consensus.py。", size=9.2, color="718096", italic=True, after=0)

    add_figure_page(
        doc,
        trap,
        1,
        "困人报警逻辑分析判断流程",
        "困人报警不是由单帧人员检测直接触发，而是由有效视频、稳定闭门、空轿厢基准、连续人员证据、静止状态和持续时间阈值共同构成。任一安全证据失效，计时暂停并要求恢复后重新积累。",
        [
            ("视频证据", "检查帧是否存在、是否新鲜、是否冻结或异常；异常时输出 UNKNOWN，暂停所有安全报警计时。"),
            ("人员证据", "先验证空轿厢基准，再融合前景/轮廓与可选 AI 复核；单帧、UNCERTAIN 或过期 AI 结果不能直接升级困人。"),
            ("状态机", "仅当门稳定关闭、轿厢静止且连续人员证据达到共识后进入 SUSPECT，trap_timer 达到 T_trap 且不在冷却期才产生报警。"),
            ("证据留存", "报警触发边沿冻结门状态、人员/占用状态、轨迹、录像、参数快照和版本信息，供复核与人工反馈。"),
        ],
    )
    add_figure_page(
        doc,
        block,
        2,
        "挡门报警逻辑分析判断流程",
        "挡门判断将“门打开时间”与“门口存在持续静止目标”分离。门口正常穿行会产生活动目标并进入抑制分支，只有在持续开门达到阈值且门槛 ROI 确认静止目标后，才允许触发挡门报警。",
        [
            ("门状态", "只有稳定 OPEN 才累计 door_timer；OPENING、CLOSING、UNKNOWN 或视频异常不计入挡门时间。"),
            ("穿行抑制", "门槛 ROI 计算相邻帧活动比例；检测到穿行时清零 quiet_timer，并保留短暂流动宽限期，避免正常进出误报。"),
            ("目标确认", "以参考帧差异识别门口目标，以“目标存在且当前不活动”作为 stationary_target；无静止目标不触发报警。"),
            ("报警输出", "满足 T_block 与 T_quiet 后生成挡门报警，并关联门槛 ROI、活动统计、录像和参数版本。"),
        ],
    )
    add_figure_page(
        doc,
        cycle,
        3,
        "异常开关门报警逻辑分析判断流程",
        "异常开关门只统计完整的门阶段周期。系统通过显式 OPENING、OPEN、CLOSING、CLOSED 阶段维护门周期状态；阶段缺失、非法跳转、视频异常都会清空周期历史，避免把零散片段拼接成异常周期。",
        [
            ("阶段识别", "门状态由门缝 ROI 的方差、边缘和连续帧时序输出；TRANSITIONING 或 UNKNOWN 只用于诊断，不参与周期计数。"),
            ("完整周期", "只有 CLOSING→CLOSED 到达时才记录一个完整周期；CLOSING→OPENING 只增加 reopen_count，不算完成周期。"),
            ("窗口计数", "完整周期进入 W_cycle 滑动窗口，移除窗口外记录；周期数达到 N_cycle 且冷却期结束才允许触发。"),
            ("证据留存", "报警记录 cycle_count、窗口长度、阈值、阶段和 reopen_count，并关联触发时录像与门状态。"),
        ],
    )
    doc.save(FINAL_DOC)
    DOCS_COPY.write_bytes(FINAL_DOC.read_bytes())
    print(FINAL_DOC)


if __name__ == "__main__":
    build_doc()
