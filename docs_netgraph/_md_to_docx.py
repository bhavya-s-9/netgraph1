"""One-shot Markdown -> DOCX converter for INTERVIEW_PREP_MASTER.md.

Handles headings, bold, italic, inline code, fenced code blocks, tables,
bullet/numbered lists, horizontal rules and blockquotes. Not a full CommonMark
parser -- targeted at the constructs used in the source document.
"""

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt, RGBColor, Inches

SRC = Path(r"c:\Users\ZDYP1335\OneDrive - orange.com\Bureau\Netgraph\docs_netgraph\INTERVIEW_PREP_MASTER.md")
DST = Path(r"c:\Users\ZDYP1335\OneDrive - orange.com\Bureau\Netgraph\docs_netgraph\INTERVIEW_PREP_MASTER.docx")

INLINE_RE = re.compile(
    r"(\*\*([^*]+)\*\*)"          # bold
    r"|(`([^`]+)`)"                # inline code
    r"|(\*([^*]+)\*)"              # italic
)


def add_hr(paragraph):
    p = paragraph._p
    pPr = p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "999999")
    pBdr.append(bottom)
    pPr.append(pBdr)


def add_inline(paragraph, text):
    """Add text to paragraph, honouring bold / italic / inline-code spans."""
    pos = 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            paragraph.add_run(text[pos:m.start()])
        if m.group(1):  # bold
            r = paragraph.add_run(m.group(2))
            r.bold = True
        elif m.group(3):  # inline code
            r = paragraph.add_run(m.group(4))
            r.font.name = "Consolas"
            r.font.size = Pt(9)
            r.font.color.rgb = RGBColor(0x99, 0x33, 0x33)
        elif m.group(5):  # italic
            r = paragraph.add_run(m.group(6))
            r.italic = True
        pos = m.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


def set_cell_shading(cell, color_hex):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color_hex)
    tc_pr.append(shd)


def add_table(doc, rows):
    """rows[0] is header. Cells contain raw markdown; inline formatting applied."""
    n_cols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=n_cols)
    table.style = "Light Grid Accent 1"
    for i, row in enumerate(rows):
        for j in range(n_cols):
            cell = table.rows[i].cells[j]
            cell.text = ""
            content = row[j] if j < len(row) else ""
            para = cell.paragraphs[0]
            add_inline(para, content)
            if i == 0:
                for run in para.runs:
                    run.bold = True
                set_cell_shading(cell, "E7EFF9")
    doc.add_paragraph()


def add_code_block(doc, code_lines):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.15)
    p.paragraph_format.space_after = Pt(6)
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "F5F5F5")
    pPr.append(shd)
    run = p.add_run("\n".join(code_lines))
    run.font.name = "Consolas"
    run.font.size = Pt(9)


def render(md_text):
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    for heading_name, size, bold in [
        ("Heading 1", 22, True),
        ("Heading 2", 16, True),
        ("Heading 3", 13, True),
        ("Heading 4", 11, True),
    ]:
        h = doc.styles[heading_name]
        h.font.size = Pt(size)
        h.font.bold = bold
        h.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)

    lines = md_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]

        # Fenced code block
        if line.startswith("```"):
            j = i + 1
            code = []
            while j < len(lines) and not lines[j].startswith("```"):
                code.append(lines[j])
                j += 1
            add_code_block(doc, code)
            i = j + 1
            continue

        # Horizontal rule
        if line.strip() in ("---", "***", "___") and line.startswith("---"):
            p = doc.add_paragraph()
            add_hr(p)
            i += 1
            continue

        # Heading
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = min(len(m.group(1)), 4)
            heading_text = m.group(2).strip()
            p = doc.add_heading(level=level)
            add_inline(p, heading_text)
            i += 1
            continue

        # Blockquote
        if line.startswith("> "):
            quote_lines = []
            while i < len(lines) and lines[i].startswith("> "):
                quote_lines.append(lines[i][2:])
                i += 1
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.3)
            pPr = p._p.get_or_add_pPr()
            pBdr = OxmlElement("w:pBdr")
            left = OxmlElement("w:left")
            left.set(qn("w:val"), "single")
            left.set(qn("w:sz"), "24")
            left.set(qn("w:space"), "8")
            left.set(qn("w:color"), "4A90D9")
            pBdr.append(left)
            pPr.append(pBdr)
            add_inline(p, " ".join(quote_lines))
            for run in p.runs:
                run.italic = True
            continue

        # Table
        if line.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-\|:]+\|\s*$", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row_line = lines[i].strip().strip("|")
                if re.match(r"^[\s\-\|:]+$", row_line):
                    i += 1
                    continue
                cells = [c.strip() for c in row_line.split("|")]
                rows.append(cells)
                i += 1
            add_table(doc, rows)
            continue

        # Bullet list
        if re.match(r"^\s*[-*]\s+", line):
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                item_text = re.sub(r"^\s*[-*]\s+", "", lines[i])
                p = doc.add_paragraph(style="List Bullet")
                add_inline(p, item_text)
                i += 1
            continue

        # Ordered list
        if re.match(r"^\s*\d+\.\s+", line):
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                item_text = re.sub(r"^\s*\d+\.\s+", "", lines[i])
                p = doc.add_paragraph(style="List Number")
                add_inline(p, item_text)
                i += 1
            continue

        # Blank line
        if not line.strip():
            i += 1
            continue

        # Paragraph (may span multiple lines until blank)
        para_lines = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not (
            lines[i].startswith("#") or lines[i].startswith("```") or lines[i].startswith("> ")
            or lines[i].strip().startswith("|") or re.match(r"^\s*[-*]\s+", lines[i])
            or re.match(r"^\s*\d+\.\s+", lines[i]) or lines[i].strip() in ("---", "***", "___")
        ):
            para_lines.append(lines[i])
            i += 1
        p = doc.add_paragraph()
        add_inline(p, " ".join(para_lines))

    return doc


def main():
    md = SRC.read_text(encoding="utf-8")
    doc = render(md)
    doc.save(DST)
    print(f"Wrote {DST}")


if __name__ == "__main__":
    main()
