from __future__ import annotations

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


def set_page_layout(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)

    # python-docx may retain an empty zoom node from the base template.
    # Word opens it, but strict OOXML validation requires a percentage.
    zoom = doc.settings.element.find(qn("w:zoom"))
    if zoom is not None:
        zoom.set(qn("w:percent"), "100")


def set_default_style(doc: Document) -> None:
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


def add_page_number(paragraph) -> None:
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


def configure_header_footer(doc: Document, header_text: str) -> None:
    section = doc.sections[0]

    header_para = section.header.paragraphs[0]
    header_para.clear()
    header_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header_para.add_run(header_text)
    header_run.font.name = "Microsoft YaHei"
    header_run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    header_run.font.size = Pt(9)

    footer_para = section.footer.paragraphs[0]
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


def add_toc_paragraph(paragraph) -> None:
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


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        doc.add_paragraph(item, style="List Bullet")


def add_numbered(doc: Document, items: list[str]) -> None:
    for item in items:
        doc.add_paragraph(item, style="List Number")


def set_cell_text(cell, text: str, *, bold: bool = False, align=WD_ALIGN_PARAGRAPH.LEFT, size: float = 10) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run(text)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_table(
    doc: Document,
    rows: list[list[str]],
    widths_cm: list[float] | None = None,
    *,
    header_center: bool = True,
):
    table = doc.add_table(rows=1, cols=len(rows[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    for column_index, value in enumerate(rows[0]):
        set_cell_text(
            table.rows[0].cells[column_index],
            value,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER if header_center else WD_ALIGN_PARAGRAPH.LEFT,
        )

    for row in rows[1:]:
        row_cells = table.add_row().cells
        for column_index, value in enumerate(row):
            set_cell_text(row_cells[column_index], value)

    if widths_cm:
        for row in table.rows:
            for column_index, width_cm in enumerate(widths_cm):
                row.cells[column_index].width = Cm(width_cm)

    return table


def add_cover(
    doc: Document,
    *,
    title_lines: list[str],
    subtitle_lines: list[str],
    info_rows: list[list[str]] | None = None,
    reminder: str | None = None,
) -> None:
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("\n".join(title_lines))
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(24)
    run.bold = True

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.space_before = Pt(18)
    for line in subtitle_lines:
        subtitle_run = subtitle.add_run(f"{line}\n")
        subtitle_run.font.name = "Microsoft YaHei"
        subtitle_run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        subtitle_run.font.size = Pt(12)

    if info_rows:
        add_table(doc, info_rows, widths_cm=[4.1, 11.7])

    if reminder:
        note = doc.add_paragraph()
        note.alignment = WD_ALIGN_PARAGRAPH.CENTER
        note.space_before = Pt(18)
        note_run = note.add_run(reminder)
        note_run.font.name = "Microsoft YaHei"
        note_run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        note_run.font.size = Pt(11)
        note_run.bold = True

    doc.add_page_break()


def create_document(header_text: str) -> Document:
    doc = Document()
    set_page_layout(doc)
    set_default_style(doc)
    configure_header_footer(doc, header_text)
    return doc
