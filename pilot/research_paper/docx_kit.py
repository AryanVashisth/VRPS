"""Small layer over python-docx: journal styles, inline markup, Word equations, tables that float across both columns.

Inline markup used by build_paper.py
  [@key,key]  citation, numbered by first use and linked to the reference list
  {f:name} {t:name}  "Fig. 2", "Table 3", linked; numbered by the order given to Paper
  ~x~ subscript, ^x^ superscript, *x* italic, [[x]] placeholder the authors must fill in (highlighted)
"""
from __future__ import annotations

import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor

FONT, LINK = "Cambria", RGBColor(0x00, 0x72, 0xB2)
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
PAGE_W, PAGE_H, SIDE, GAP = 210, 297, 15.5, 7
WIDE = PAGE_W - 2 * SIDE
COL = (WIDE - GAP) / 2
TOKEN = re.compile(r"\[@([^\]]+)\]|\{([ft]):(\w+)\}|\[\[(.+?)\]\]|~([^~]+)~|\^([^^]+)\^|\*([^*]+)\*")


def twips(mm: float) -> int:
    return round(mm * 56.6929)


def el(tag: str, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


# ---------------------------------------------------------------- equations (OMML)
def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def mr(t: str, plain: bool = False) -> str:
    sty = '<m:rPr><m:sty m:val="p"/></m:rPr>' if plain else ""
    return f'<m:r>{sty}<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/></w:rPr><m:t xml:space="preserve">{esc(t)}</m:t></m:r>'


def mt(t: str) -> str:
    return mr(t, True)


def frac(a: str, b: str) -> str:
    return f"<m:f><m:num>{a}</m:num><m:den>{b}</m:den></m:f>"


def sub(a: str, b: str) -> str:
    return f"<m:sSub><m:e>{a}</m:e><m:sub>{b}</m:sub></m:sSub>"


def subsup(a: str, b: str, c: str) -> str:
    return f"<m:sSubSup><m:e>{a}</m:e><m:sub>{b}</m:sub><m:sup>{c}</m:sup></m:sSubSup>"


def root(a: str) -> str:
    return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{a}</m:e></m:rad>'


def paren(a: str, left: str = "(", right: str = ")") -> str:
    return f'<m:d><m:dPr><m:begChr m:val="{left}"/><m:endChr m:val="{right}"/></m:dPr><m:e>{a}</m:e></m:d>'


def total(under: str, body: str) -> str:
    return f'<m:nary><m:naryPr><m:chr m:val="∑"/><m:limLoc m:val="undOvr"/><m:supHide m:val="1"/></m:naryPr><m:sub>{under}</m:sub><m:sup/><m:e>{body}</m:e></m:nary>'


def lim(name: str, under: str) -> str:
    return f"<m:limLow><m:e>{mt(name)}</m:e><m:lim>{under}</m:lim></m:limLow>"


# ---------------------------------------------------------------- document
class Paper:
    def __init__(self, figures: list[str], tables: list[str], references: dict, title: str):
        self.numbers = {**{("f", n): i for i, n in enumerate(figures, 1)}, **{("t", n): i for i, n in enumerate(tables, 1)}}
        self.references, self.cited, self.marks, self.eq = references, [], 0, 0
        self.doc = Document()
        self.doc.core_properties.author, self.doc.core_properties.title, self.doc.core_properties.comments = "", title, ""
        self._styles()
        s = self.doc.sections[0]
        self._page(s)
        s.different_first_page_header_footer = True
        settings = self.doc.settings.element
        settings.insert(0, el("w:autoHyphenation", val="1"))
        settings.insert(1, el("w:doNotHyphenateCaps", val="1"))

    def _page(self, s) -> None:
        s.page_width, s.page_height = Mm(PAGE_W), Mm(PAGE_H)
        s.left_margin = s.right_margin = Mm(SIDE)
        s.top_margin, s.bottom_margin, s.header_distance, s.footer_distance = Mm(19), Mm(18), Mm(10), Mm(9)

    def _styles(self) -> None:
        def style(name, size, bold=False, italic=False, before=0, after=0, line=1.06, base=None):
            st = self.doc.styles[name] if name in [x.name for x in self.doc.styles] else self.doc.styles.add_style(name, 1)
            if base:
                st.base_style = self.doc.styles[base]
            st.font.name, st.font.size, st.font.bold, st.font.italic = FONT, Pt(size), bold, italic
            st.font.color.rgb = RGBColor(0, 0, 0)
            rf = st.element.get_or_add_rPr().get_or_add_rFonts()
            for a in list(rf.attrib):
                if "Theme" in a or "theme" in a:
                    del rf.attrib[a]
            for a in ("ascii", "hAnsi", "eastAsia", "cs"):
                rf.set(qn("w:" + a), FONT)
            pf = st.paragraph_format
            pf.space_before, pf.space_after, pf.line_spacing, pf.widow_control = Pt(before), Pt(after), line, True
            return st

        style("Normal", 9)
        style("Body Para", 9, base="Normal").paragraph_format.first_line_indent = Mm(4)
        for n, (b, i, before, after) in {1: (True, False, 11, 6), 2: (False, True, 9, 5), 3: (False, True, 6, 3)}.items():
            style(f"Heading {n}", 9, b, i, before, after).paragraph_format.keep_with_next = True
        style("Title", 17, before=6, after=8, line=1.1)
        borders = self.doc.styles["Title"].element.get_or_add_pPr().find(qn("w:pBdr"))
        if borders is not None:
            self.doc.styles["Title"].element.pPr.remove(borders)
        style("Table Text", 7.5, base="Normal", line=1.0)
        head = style("Table Head", 7.5, base="Table Text", line=1.0).element.pPr
        head.find(qn("w:spacing")).addprevious(el("w:suppressAutoHyphens"))
        style("Caption Text", 7.7, base="Normal", line=1.05)
        style("Reference", 7.3, base="Normal", after=1.2, line=1.0)
        li = style("Highlight", 9, base="Normal", after=2)
        li.paragraph_format.left_indent, li.paragraph_format.first_line_indent = Mm(4), Mm(-3.4)

    # ------------------------------------------------ inline text
    def _link(self, p, text: str, anchor: str, size=None) -> None:
        h = OxmlElement("w:hyperlink")
        h.set(qn("w:anchor"), anchor)
        run = p.add_run(text)
        run.font.color.rgb = LINK
        if size:
            run.font.size = Pt(size)
        h.append(run._r)
        p._p.append(h)

    def number(self, key: str) -> int:
        if key not in self.references:
            raise KeyError(f"unknown reference {key}")
        if key not in self.cited:
            self.cited.append(key)
        return self.cited.index(key) + 1

    def text(self, p, s: str, bold: bool = False, italic: bool = False, size=None):
        def plain(t, **kw):
            if not t:
                return
            r = p.add_run(t)
            r.bold, r.italic = bold or None, italic or None
            if size:
                r.font.size = Pt(size)
            for k, v in kw.items():
                setattr(r.font, k, v)
        at = 0
        for m in TOKEN.finditer(s):
            plain(s[at:m.start()])
            cite, kind, name, todo, low, high, ital = m.groups()
            if cite:
                nums = sorted((self.number(k.strip()), k.strip()) for k in cite.split(","))
                plain("[")
                for i, (n, k) in enumerate(nums):
                    if i:
                        plain(",")
                    self._link(p, str(n), "ref_" + k, size)
                plain("]")
            elif kind:
                self._link(p, f"{'Fig.' if kind == 'f' else 'Table'}\u00a0{self.numbers[(kind, name)]}", f"{kind}_{name}", size)
            elif todo:
                plain(f"[{todo}]", highlight_color=WD_COLOR_INDEX.YELLOW)
            elif low:
                plain(low, subscript=True)
            elif high:
                plain(high, superscript=True)
            else:
                self.text(p, ital, bold=bold, italic=True, size=size)
            at = m.end()
        plain(s[at:])
        return p

    def para(self, s: str, style: str = "Body Para", align=WD_ALIGN_PARAGRAPH.JUSTIFY, **kw):
        p = self.doc.add_paragraph(style=style)
        p.alignment = align
        return self.text(p, s, **kw)

    def heading(self, s: str, level: int = 1):
        return self.doc.add_heading(s, level)

    def bullets(self, items: list[str]) -> None:
        for s in items:
            p = self.doc.add_paragraph(style="Highlight")
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.tab_stops.add_tab_stop(Mm(4))
            self.text(p, "•\t" + s)

    def bookmark(self, p, name: str) -> None:
        self.marks += 1
        p._p.insert(1 if p._p.pPr is not None else 0, el("w:bookmarkStart", id=self.marks, name=name))
        p._p.append(el("w:bookmarkEnd", id=self.marks))

    # ------------------------------------------------ blocks
    def columns(self, n: int):
        s = self.doc.add_section(WD_SECTION.CONTINUOUS)
        self._page(s)
        cols = s._sectPr.find(qn("w:cols"))
        if cols is None:
            cols = el("w:cols")
            s._sectPr.append(cols)
        cols.set(qn("w:num"), str(n))
        cols.set(qn("w:space"), str(twips(GAP)))
        return s

    def equation(self, omml: str) -> None:
        self.eq += 1
        t = self.doc.add_table(rows=1, cols=2)
        self._grid(t, [COL - 9, 9])
        a, b = t.rows[0].cells
        a.paragraphs[0]._p.append(parse_xml(f'<m:oMathPara {M}><m:oMathParaPr><m:jc m:val="left"/></m:oMathParaPr><m:oMath>{omml}</m:oMath></m:oMathPara>'))
        b.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        b.paragraphs[0].add_run(f"({self.eq})")
        for c in (a, b):
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            c.paragraphs[0].paragraph_format.space_before = c.paragraphs[0].paragraph_format.space_after = Pt(3.5)

    def _grid(self, t, widths: list[float], pad: float = 0.0) -> None:
        t.autofit = False
        pr = t._tbl.tblPr
        for tag in ("w:tblW", "w:tblLayout", "w:tblCellMar"):
            old = pr.find(qn(tag))
            if old is not None:
                pr.remove(old)
        pr.append(el("w:tblW", w=twips(sum(widths)), type="dxa"))
        pr.append(el("w:tblLayout", type="fixed"))
        mar = el("w:tblCellMar")
        for side in ("top", "left", "bottom", "right"):
            mar.append(el("w:" + side, w=twips(pad) if side in ("left", "right") else 0, type="dxa"))
        pr.append(mar)
        for g, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
            g.set(qn("w:w"), str(twips(w)))
        for row in t.rows:
            for c, w in zip(row.cells, widths):
                c.width = Mm(w)

    def _float(self, t, where: str) -> None:
        """Put the table at the top or bottom of the page it is anchored on, across both columns."""
        pr = t._tbl.tblPr
        old = pr.find(qn("w:tblpPr"))
        if old is not None:
            pr.remove(old)
        gap = twips(4.5)
        p = el("w:tblpPr", leftFromText=0, rightFromText=0, topFromText=gap if where == "bottom" else 0, bottomFromText=gap if where == "top" else 0,
               vertAnchor="margin", horzAnchor="margin", tblpXSpec="center", tblpYSpec=where)
        pr.insert(1 if pr.find(qn("w:tblStyle")) is not None else 0, p)
        p.addnext(el("w:tblOverlap", val="never"))

    @staticmethod
    def _rule(cell, **sides) -> None:
        pr = cell._tc.get_or_add_tcPr()
        b = pr.find(qn("w:tcBorders"))
        if b is None:
            b = el("w:tcBorders")
            pr.append(b)
        for side in ("top", "bottom"):
            if side in sides:
                b.append(el("w:" + side, val="single", sz=sides[side], space=0, color="000000"))

    @staticmethod
    def _whole(row) -> None:
        row._tr.get_or_add_trPr().append(el("w:cantSplit"))

    def table(self, name: str, caption: str, head: list[str], rows: list[list[str]], widths: list[float], where: str | None = None,
              center: tuple = (), note: str = "", rules: tuple = (), bold_rows: tuple = ()) -> None:
        """rules: rows that get a thin line above. where: None = in the column, 'top' or 'bottom' = across the page."""
        full = WIDE if where else COL
        widths = [w * full / sum(widths) for w in widths]
        n = len(head)
        t = self.doc.add_table(rows=0, cols=n)
        cells = t.add_row().cells
        cap = cells[0].merge(cells[-1]).paragraphs[0]
        cap.style, cap.paragraph_format.space_after = "Caption Text", Pt(3)
        self.text(cap, f"Table {self.numbers[('t', name)]}", bold=True)
        cap.add_run().add_break()
        self.text(cap, caption)
        self.bookmark(cap, "t_" + name)
        for i, row in enumerate([head, *rows]):
            cells = t.add_row().cells
            for j, value in enumerate(row):
                p = cells[j].paragraphs[0]
                p.style = "Table Text" if i else "Table Head"
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j in center else WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(2 if i in (0, 1) else .8), Pt(2 if i in (0, len(rows)) else .8)
                self.text(p, value, bold=(i - 1) in bold_rows)
                if i == 0:
                    cells[j].vertical_alignment = WD_ALIGN_VERTICAL.BOTTOM
                    self._rule(cells[j], top=6, bottom=4)
                elif (i - 1) in rules:
                    self._rule(cells[j], top=2)
                if i == len(rows):
                    self._rule(cells[j], bottom=6)
        if note:
            cells = t.add_row().cells
            p = cells[0].merge(cells[-1]).paragraphs[0]
            p.style, p.paragraph_format.space_before = "Table Text", Pt(2.5)
            self.text(p, note, size=7)
        self._finish(t, widths, where, pad=.9)

    def figure(self, name: str, path: str, caption: str, where: str | None = None) -> None:
        full = WIDE if where else COL
        t = self.doc.add_table(rows=2, cols=1)
        p = t.rows[0].cells[0].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(path, width=Mm(full - .3))
        pic = p._p.find(".//" + qn("wp:docPr"))
        pic.set("descr", re.sub(r"[~^*\[\]{}@]", "", caption)[:250])
        c = t.rows[1].cells[0].paragraphs[0]
        c.style, c.alignment = "Caption Text", WD_ALIGN_PARAGRAPH.JUSTIFY
        c.paragraph_format.space_before = Pt(3)
        self.text(c, f"Fig. {self.numbers[('f', name)]}. ", bold=True)
        self.text(c, caption)
        self.bookmark(c, "f_" + name)
        self._finish(t, [full], where)

    def _finish(self, t, widths, where, pad: float = 0.0) -> None:
        self._grid(t, widths, pad)
        for i, row in enumerate(t.rows):
            self._whole(row)
            for c in row.cells:
                for p in c.paragraphs:
                    p.paragraph_format.keep_with_next = i < len(t.rows) - 1
        if where:
            self._float(t, where)
        else:  # white space around a block that stands in the column
            t.rows[0].cells[0].paragraphs[0].paragraph_format.space_before = Pt(7)
            t.rows[-1].cells[0].paragraphs[0].paragraph_format.space_after = Pt(9)

    def reference_list(self) -> None:
        for i, key in enumerate(self.cited, 1):
            p = self.doc.add_paragraph(style="Reference")
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Mm(6), Mm(-6)
            p.paragraph_format.tab_stops.add_tab_stop(Mm(6))
            p.add_run(f"[{i}]\t")
            self.text(p, self.references[key])
            self.bookmark(p, "ref_" + key)

    def running_heads(self, left: str, right: str) -> None:
        for s in self.doc.sections[1:]:
            s.different_first_page_header_footer = False
        s = self.doc.sections[0]
        h = s.header.paragraphs[0]
        h.style = "Normal"  # the Header style has a centre tab of its own
        h.paragraph_format.tab_stops.clear_all()
        h.paragraph_format.tab_stops.add_tab_stop(Mm(WIDE), WD_TAB_ALIGNMENT.RIGHT)
        self.text(h, f"{left}\t{right}", italic=True, size=7.5)
        for foot in (s.footer, s.first_page_footer):
            p = foot.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run()
            r.font.size = Pt(7.5)
            for kind, instr in (("begin", None), (None, "PAGE"), ("end", None)):
                if kind:
                    r._r.append(el("w:fldChar", fldCharType=kind))
                else:
                    e = OxmlElement("w:instrText")
                    e.text = instr
                    r._r.append(e)
