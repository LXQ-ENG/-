# -*- coding: utf-8 -*-
"""生成三份文档：用户手册、部署手册、测试报告（docx + md）。"""
from __future__ import annotations

import json
import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DOCX = r"C:\Users\liaoxiangqiang\Downloads\课程实践-第40组-奶茶系统\文档"
OUT_MD = os.path.join(BASE, "doc")
FONT = "宋体"
MONO = "Consolas"
VERSION = "V2.5.0"
DATE = "2026-12-07"
GROUP = "第 40 组"


# ------------------------------------------------------------------ 渲染工具
def set_font(run, name=FONT, size=10.5, bold=False, color=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia"):
        rf.set(qn(a), name)
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = color


def shade(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


class Doc:
    def __init__(self, title):
        self.d = Document()
        sec = self.d.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2.4)
        sec.top_margin = sec.bottom_margin = Cm(2.2)
        self.md = ["# " + title, ""]
        self.title = title

    # ---------------- 基础块
    def h1(self, text):
        p = self.d.add_paragraph()
        p.paragraph_format.space_before = Pt(16)
        p.paragraph_format.space_after = Pt(8)
        set_font(p.add_run(text), "黑体", 16, True)
        self.md += ["", "## " + text, ""]

    def h2(self, text):
        p = self.d.add_paragraph()
        p.paragraph_format.space_before = Pt(12)
        p.paragraph_format.space_after = Pt(6)
        set_font(p.add_run(text), "黑体", 13, True)
        self.md += ["", "### " + text, ""]

    def h3(self, text):
        p = self.d.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(4)
        set_font(p.add_run(text), "黑体", 11.5, True)
        self.md += ["", "#### " + text, ""]

    def p(self, text, indent=True):
        p = self.d.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(2)
        pf.space_after = Pt(4)
        pf.line_spacing = 1.5
        if indent:
            pf.first_line_indent = Pt(21)
        set_font(p.add_run(text), FONT, 10.5)
        self.md.append(text)
        self.md.append("")

    def bullets(self, items):
        for it in items:
            p = self.d.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Pt(24)
            pf.first_line_indent = Pt(-12)
            pf.space_before = Pt(1)
            pf.space_after = Pt(2)
            pf.line_spacing = 1.35
            set_font(p.add_run("● " + it), FONT, 10.5)
            self.md.append("- " + it)
        self.md.append("")

    def steps(self, items):
        for i, it in enumerate(items, 1):
            p = self.d.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Pt(24)
            pf.first_line_indent = Pt(-12)
            pf.space_before = Pt(1)
            pf.space_after = Pt(3)
            pf.line_spacing = 1.4
            set_font(p.add_run("%d. " % i), FONT, 10.5, True)
            set_font(p.add_run(it), FONT, 10.5)
            self.md.append("%d. %s" % (i, it))
        self.md.append("")

    def code(self, text):
        p = self.d.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Pt(12)
        pf.space_before = Pt(4)
        pf.space_after = Pt(6)
        pf.line_spacing = 1.15
        pPr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        for edge in ("top", "left", "bottom", "right"):
            el = OxmlElement("w:%s" % edge)
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), "4")
            el.set(qn("w:space"), "4")
            el.set(qn("w:color"), "D0D7DE")
            bdr.append(el)
        pPr.append(bdr)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), "F6F8FA")
        pPr.append(shd)
        for line in text.split("\n"):
            run = p.add_run(line)
            set_font(run, MONO, 9)
            run.add_break() if line != text.split("\n")[-1] else None
        self.md += ["```", text, "```", ""]

    def table(self, headers, rows, widths=None, size=9):
        t = self.d.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False

        def fill(cell, text, bold=False, head=False):
            cell.text = ""
            para = cell.paragraphs[0]
            para.paragraph_format.line_spacing = 1.15
            para.paragraph_format.space_before = Pt(1)
            para.paragraph_format.space_after = Pt(1)
            set_font(para.add_run(str(text)), FONT, size, bold)
            if head:
                shade(cell, "EEF2F7")

        for i, h in enumerate(headers):
            fill(t.rows[0].cells[i], h, True, True)
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                fill(cells[i], v)
        if widths:
            for i, w in enumerate(widths):
                for r in t.rows:
                    r.cells[i].width = Cm(w)
                t.columns[i].width = Cm(w)
        sp = self.d.add_paragraph()
        sp.paragraph_format.space_after = Pt(2)
        self.md.append("| " + " | ".join(str(h) for h in headers) + " |")
        self.md.append("|" + "|".join(["---"] * len(headers)) + "|")
        for row in rows:
            self.md.append("| " + " | ".join(str(v).replace("|", "\\|")
                                             for v in row) + " |")
        self.md.append("")

    def image(self, path, width_cm=15.0, caption=None):
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        p.add_run().add_picture(path, width=Cm(width_cm))
        if caption:
            cp = self.d.add_paragraph()
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.space_after = Pt(8)
            set_font(cp.add_run(caption), FONT, 9, True)
            self.md += ["![%s](%s)" % (caption, os.path.basename(path)), ""]

    def cover(self, title, subtitle=""):
        for _ in range(2):
            self.d.add_paragraph()
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run(title), "黑体", 24, True)
        if subtitle:
            p2 = self.d.add_paragraph()
            p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            set_font(p2.add_run(subtitle), "黑体", 14)
        for _ in range(3):
            self.d.add_paragraph()
        info = [("文档版本", VERSION), ("编写小组", GROUP),
                ("编写日期", DATE), ("适用系统", "茶序（ChaXu）智慧奶茶门店运营系统"),
                ("仓库地址", "https://github.com/LXQ-ENG/-")]
        for k, v in info:
            p = self.d.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            set_font(p.add_run("%s：%s" % (k, v)), FONT, 11)
        self.d.add_page_break()
        self.md += ["", "---", "",
                    "版本：%s ｜ 编写：%s ｜ 日期：%s" % (VERSION, GROUP, DATE), ""]

    def save(self, name):
        os.makedirs(OUT_DOCX, exist_ok=True)
        os.makedirs(OUT_MD, exist_ok=True)
        docx_path = os.path.join(OUT_DOCX, name + ".docx")
        md_path = os.path.join(OUT_MD, name + ".md")
        self.d.save(docx_path)
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("\n".join(self.md) + "\n")
        print("saved:", docx_path)
        print("saved:", md_path)
        return docx_path
