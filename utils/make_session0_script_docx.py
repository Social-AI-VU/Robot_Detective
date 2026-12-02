"""
Word version of a Markdown script (session 0 or an episode), next to the Markdown file.

    python utils/make_session0_script_docx.py                      # the session 0 script
    python utils/make_session0_script_docx.py "<path>.md" ...      # other scripts, e.g. episode 1
    python utils/make_session0_script_docx.py --all                # every generated "... - script ....md" in Episode Scripts

Make the Markdown first with make_session0_script_md.py or make_episode_script_md.py.
Needs python-docx (pip install python-docx).
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "Detective_Data" / "Episode Scripts"
SOURCE = SCRIPTS / "Sessie 0 - script.md"

FONT = "Calibri"
ROBIN = RGBColor(0x1F, 0x4E, 0x9A)
GREY = RGBColor(0x59, 0x59, 0x59)
BOX_FILL = "FFF4D6"     # researcher blocks
BOX_LINE = "E0A800"
HEAD_FILL = "DCE6F2"    # table header

TOKEN = re.compile(r"(\*\*.+?\*\*|\*[^*]+?\*|`[^`]+?`)")


def add_inline(par, text, italic=False, color=None):
    """Add text with **bold**, *italic* and `code` to a paragraph."""
    for piece in TOKEN.split(text):
        if not piece:
            continue
        bold, ital, code = False, italic, False
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            piece, bold = piece[2:-2], True
        elif piece.startswith("`") and piece.endswith("`"):
            piece, code = piece[1:-1], True
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            piece, ital = piece[1:-1], True
        run = par.add_run(piece)
        run.bold, run.italic = bold or None, ital or None
        if code:
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        if color is not None:
            run.font.color.rgb = color


def add_line(par, line):
    """One Markdown line: a whole-line *...* is an italic stage direction."""
    line = line.strip()
    if re.fullmatch(r"\*(?!\*).*[^*]\*", line):
        add_inline(par, line[1:-1], italic=True, color=GREY)
    elif line.startswith("**Robin:**"):
        run = par.add_run("Robin: ")
        run.bold = True
        run.font.color.rgb = ROBIN
        add_inline(par, line[len("**Robin:**"):].strip())
    else:
        add_inline(par, line)


def paragraph(container, lines, indent=0.0, style=None, space_after=6):
    par = container.add_paragraph(style=style)
    par.paragraph_format.space_after = Pt(space_after)
    if indent:
        par.paragraph_format.left_indent = Cm(indent)
    for i, line in enumerate(lines):
        if i:
            par.add_run().add_break(WD_BREAK.LINE)
        add_line(par, line)
    return par


def shade(cell, fill, line=None):
    props = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    props.append(shd)
    if line:
        borders = OxmlElement("w:tcBorders")
        for side in ("top", "left", "bottom", "right"):
            b = OxmlElement(f"w:{side}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "12" if side == "left" else "4")
            b.set(qn("w:color"), line)
            borders.append(b)
        props.append(borders)


def researcher_box(doc, lines, indent=0.0):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    row_props = table.rows[0]._tr.get_or_add_trPr()
    row_props.append(OxmlElement("w:cantSplit"))   # keep a researcher block on one page
    cell = table.cell(0, 0)
    cell.width = Cm(16 - indent)
    shade(cell, BOX_FILL, BOX_LINE)
    cell.paragraphs[0]._p.getparent().remove(cell.paragraphs[0]._p)
    for line in lines:
        if line.startswith("- "):
            paragraph(cell, [line[2:]], style="List Bullet", space_after=2)
        else:
            paragraph(cell, [line], space_after=3)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def md_table(doc, rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows if not re.match(r"\|[-| ]+\|$", r)]
    widths = [Cm(2.6), Cm(9.4), Cm(4.0)]
    table = doc.add_table(rows=len(cells), cols=len(cells[0]))
    table.style = "Table Grid"
    for r, row in enumerate(cells):
        for c, text in enumerate(row):
            cell = table.cell(r, c)
            cell.width = widths[c]
            par = cell.paragraphs[0]
            add_inline(par, f"**{text}**" if r == 0 else text)
            if r == 0:
                shade(cell, HEAD_FILL)
    doc.add_paragraph()


def setup(doc):
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Cm(2.5))
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = FONT, Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    for name, size, before in (("Title", 24, 0), ("Heading 1", 15, 18), ("Heading 2", 12, 10)):
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.bold = FONT, Pt(size), True
        style.font.color.rgb = ROBIN
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(6)
        style.paragraph_format.keep_with_next = True
    # page numbers in the footer
    footer = section.footer.paragraphs[0]
    footer.alignment = 1
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        run = footer.add_run()
        if kind:
            fld = OxmlElement("w:fldChar")
            fld.set(qn("w:fldCharType"), kind)
            run._r.append(fld)
        else:
            instr = OxmlElement("w:instrText")
            instr.set(qn("xml:space"), "preserve")
            instr.text = text
            run._r.append(instr)


def groups(lines):
    """Split into blocks separated by blank lines (a list item may continue on the next lines)."""
    block = []
    for line in lines:
        if line.strip():
            block.append(line.rstrip("\n"))
        elif block:
            yield block
            block = []
    if block:
        yield block


def convert(source):
    doc = Document()
    setup(doc)
    new_page = False
    for block in groups(source.read_text(encoding="utf-8").splitlines()):
        first = block[0]
        if first.startswith("# "):
            doc.add_paragraph(first[2:], style="Title")
        elif first.startswith("### "):
            doc.add_paragraph(first[4:], style="Heading 2")
        elif first.startswith("## "):
            heading = doc.add_paragraph(first[3:], style="Heading 1")
            heading.paragraph_format.page_break_before, new_page = new_page or None, False
        elif first.strip() == "---":
            new_page = True     # the appendices start on a new page
        elif first.startswith("|"):
            md_table(doc, block)
        elif first.startswith(">"):
            researcher_box(doc, [re.sub(r"^>\s?", "", l).strip() for l in block])
        elif first.startswith("  "):     # the lines under a branch case
            paragraph(doc, block, indent=1.2)
        elif first.startswith("- "):
            # bullets; a block may start with a bold label line before the bullets (appendix B)
            for line in block:
                if re.match(r"\s{2,}- ", line):  # a nested bullet
                    paragraph(doc, [line.strip()[2:]], style="List Bullet 2", space_after=2)
                elif line.startswith("- "):
                    branch_label = line.startswith("- *") and line.endswith(":*")
                    style = None if branch_label else "List Bullet"
                    par = paragraph(doc, [line[2:]], indent=0.6 if style is None else 0, style=style,
                                    space_after=2 if style else 4)
                else:
                    paragraph(doc, [line], space_after=2)
        elif any(l.startswith("- ") for l in block):
            paragraph(doc, [block[0]], space_after=2)
            for line in block[1:]:
                paragraph(doc, [line[2:]], style="List Bullet", space_after=2)
        else:
            par = paragraph(doc, block)
            if first.startswith("**De oplossing**"):
                par.paragraph_format.space_before = Pt(10)
    out = source.with_suffix(".docx")
    doc.save(out)
    print(f"written: {out.relative_to(REPO)}")


def main():
    args = sys.argv[1:]
    sources = sorted(SCRIPTS.glob("* - script*.md")) if args == ["--all"] else [Path(a).resolve() for a in args] or [SOURCE]
    for source in sources:
        convert(source)


if __name__ == "__main__":
    main()
