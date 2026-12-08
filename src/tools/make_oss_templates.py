# -*- coding: utf-8 -*-
"""按 PDF 模板重建两份 Word 模板（真实表格 + 占位框，便于直接填写）。"""
from __future__ import annotations

import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT_DIR = r"C:\Users\liaoxiangqiang\Downloads\课程实践-第40组-奶茶系统\文档"
FONT = "宋体"
GRAY = RGBColor(0x66, 0x66, 0x66)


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


class Doc:
    def __init__(self):
        self.d = Document()
        sec = self.d.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2.4)
        sec.top_margin = sec.bottom_margin = Cm(2.2)

    def title(self, text, sub=None):
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(6)
        set_font(p.add_run(text), "黑体", 20, True)
        if sub:
            q = self.d.add_paragraph()
            q.alignment = WD_ALIGN_PARAGRAPH.CENTER
            q.paragraph_format.space_after = Pt(14)
            set_font(q.add_run(sub), FONT, 11)

    def h1(self, text):
        p = self.d.add_paragraph()
        p.paragraph_format.space_before = Pt(14)
        p.paragraph_format.space_after = Pt(6)
        set_font(p.add_run(text), "黑体", 14, True)

    def h2(self, text):
        p = self.d.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        set_font(p.add_run(text), "黑体", 12, True)

    def p(self, text, indent=True, gray=False):
        p = self.d.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing = 1.5
        pf.space_after = Pt(4)
        if indent:
            pf.first_line_indent = Pt(21)
        set_font(p.add_run(text), FONT, 10.5, color=GRAY if gray else None)
        return p

    def hint(self, text):
        """模板里的 //<说明…> 提示，灰色小字。"""
        p = self.d.add_paragraph()
        p.paragraph_format.line_spacing = 1.35
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.left_indent = Pt(12)
        set_font(p.add_run(text), FONT, 9.5, color=GRAY)

    def box(self, text, height_cm=4.2):
        """图片/原型占位框。"""
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(6)
        pPr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        for edge in ("top", "left", "bottom", "right"):
            el = OxmlElement("w:%s" % edge)
            el.set(qn("w:val"), "dashed")
            el.set(qn("w:sz"), "6")
            el.set(qn("w:space"), "12")
            el.set(qn("w:color"), "AAAAAA")
            bdr.append(el)
        pPr.append(bdr)
        for _ in range(int(height_cm * 2)):
            p.add_run().add_break()
        set_font(p.add_run(text), FONT, 9.5, color=GRAY)
        return p

    def caption(self, text):
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(8)
        set_font(p.add_run(text), FONT, 9, True)

    def table(self, headers, rows, widths):
        t = self.d.add_table(rows=1, cols=len(headers))
        try:
            t.style = "Table Grid"
        except KeyError:
            borders = OxmlElement("w:tblBorders")
            for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
                el = OxmlElement("w:%s" % edge)
                el.set(qn("w:val"), "single")
                el.set(qn("w:sz"), "4")
                el.set(qn("w:space"), "0")
                el.set(qn("w:color"), "000000")
                borders.append(el)
            t._tbl.tblPr.append(borders)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False

        def fill(cell, text, bold=False, head=False):
            cell.text = ""
            q = cell.paragraphs[0]
            q.paragraph_format.line_spacing = 1.15
            q.paragraph_format.space_before = Pt(1)
            q.paragraph_format.space_after = Pt(1)
            set_font(q.add_run(str(text)), FONT, 9, bold)
            if head:
                tcPr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:fill"), "EEF2F7")
                tcPr.append(shd)

        for i, h in enumerate(headers):
            fill(t.rows[0].cells[i], h, True, True)
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                fill(cells[i], v)
        # 禁止行内跨页断开，避免表格出现半行
        for r in t.rows:
            trPr = r._tr.get_or_add_trPr()
            if trPr.find(qn("w:cantSplit")) is None:
                trPr.append(OxmlElement("w:cantSplit"))
        for i, w in enumerate(widths):
            for r in t.rows:
                r.cells[i].width = Cm(w)
            t.columns[i].width = Cm(w)
        sp = self.d.add_paragraph()
        sp.paragraph_format.space_after = Pt(4)
        return t

    def save(self, name):
        os.makedirs(OUT_DIR, exist_ok=True)
        path = os.path.join(OUT_DIR, name)
        self.d.save(path)
        print("saved:", path)
        return path


# ===================================================================== 模板一
def build_quality_template():
    d = Doc()
    d.title("开源软件质量分析报告", "撰写人员：***　　班级：***　　学号：***　　日期：***")

    d.h1("1. 待分析开源软件概述")
    d.hint("//<介绍待分析程序代码的名称、主要功能、编程语言及代码的整体情况"
           "（如代码行数、程序包和类的数量等）>。")
    d.box("【此处填写开源软件概述；如有必要可插入项目首页或目录结构截图】", 3.0)

    d.h1("2. 软件质量分析方法及工具")
    d.h2("2.1 分析的软件质量要素")
    d.hint("//<说明分析代码的哪些质量要素，如内部质量（主要关注编码风格、设计质量等）、"
           "外部质量（如代码的缺陷、错误等）>。")
    d.table(["质量要素", "类别", "本次是否分析", "说明"],
            [["编码风格", "内部质量", "是", ""],
             ["设计质量（模块化/内聚/耦合）", "内部质量", "是", ""],
             ["可读性与注释", "内部质量", "是", ""],
             ["缺陷与错误", "外部质量", "是", ""],
             ["性能/资源占用", "外部质量", "可选", ""]],
            [6.6, 3.0, 2.6, 4.2])

    d.h2("2.2 软件质量分析方法")
    d.hint("//<说明采用什么方法分析代码质量：内部质量可用人工阅读代码、静态分析工具；"
           "外部质量可用人工阅读、对代码进行测试等>。")
    d.p("本次采用“人工阅读 + 工具分析”相结合的方法：人工阅读关注代码风格、设计原则与"
        "编程技能；工具分析使用静态分析工具对缺陷、坏味道与复杂度做量化。")

    d.h2("2.3 软件质量分析工具")
    d.hint("//<介绍代码质量分析工具，包括名称、功能、支持分析哪些方面的代码质量>，"
           "可以就介绍 SonarQube 软件工具。")
    d.table(["工具名称", "版本", "主要功能", "可分析的维度"],
            [["SonarQube", "", "静态代码分析平台，规则可配置", "缺陷、漏洞、坏味道、重复率、复杂度"],
             ["", "", "", ""],
             ["", "", "", ""]],
            [3.6, 1.8, 5.4, 5.6])

    d.h1("3. 人工分析代码的质量情况")
    d.hint("//<介绍通过人工阅读代码所发现的代码质量情况。>")

    d.h2("3.1 代码风格")
    d.hint("//<介绍相关语言的编码风格；结合具体代码片段，说明代码在多大程度上遵循了风格；"
           "给出结论。>")
    d.box("【代码片段 1：命名/缩进/注释风格示例】", 3.4)

    d.h2("3.2 代码设计")
    d.hint("//<介绍模块化、信息隐藏、高内聚、低耦合等设计原则；结合包、类、方法等具体代码，"
           "说明遵循程度并给出结论。>")
    d.box("【代码片段 2：类/方法设计示例】", 3.4)

    d.h2("3.3 编程技能")
    d.hint("//<总结该代码所体现的高水平编程方法与技能，并结合具体代码示例说明。>")

    d.h2("3.4 代码质量问题")
    d.hint("//<逐一列举通过人工阅读发现的代码质量问题和瑕疵。>")
    d.table(["编号", "位置（类/方法/行）", "问题描述", "严重程度", "建议"],
            [["Q-01", "", "", "高/中/低", ""],
             ["Q-02", "", "", "", ""],
             ["Q-03", "", "", "", ""],
             ["...", "", "", "", ""]],
            [1.6, 4.6, 6.0, 2.2, 3.8])

    d.h1("4. 工具分析代码的质量情况")
    d.hint("//<概述工具分析产生的代码质量整体情况；数量多时可选代表性的问题逐一说明，"
           "如结合 SonarQube 的分析结果。>")
    d.table(["指标", "数值", "说明"],
            [["代码行数（LOC）", "", ""],
             ["缺陷（Bugs）", "", ""],
             ["漏洞（Vulnerabilities）", "", ""],
             ["坏味道（Code Smells）", "", ""],
             ["重复率（Duplications）", "", ""],
             ["圈复杂度（Complexity）", "", ""],
             ["技术债务（Technical Debt）", "", ""]],
            [6.0, 4.0, 6.4])
    d.box("【SonarQube 总览截图】", 4.0)
    return d.save("开源软件质量分析报告(模板).docx")


# ===================================================================== 模板二
def build_reading_template():
    d = Doc()
    d.title("开源代码阅读、标注和维护文档", "撰写人员：***　　班级：***　　学号：***　　日期：***")

    d.h1("1. 开源软件的代码泛读")
    d.h2("1.1 开源软件的功能描述")
    d.p("根据对开源软件的使用以及对代码的阅读和理解，该软件的整体功能描述如下，"
        "其软件需求的用例模型如图 1 所示。")
    d.box("【图 1：用例图】", 4.6)
    d.caption("图 1. “**”开源软件的用例图")
    d.p("（1）功能 1 描述")
    d.p("……")
    d.p("（2）功能 2 描述")
    d.p("……")

    d.h2("1.2 开源软件的软件架构及各个包和类的作用")
    d.p("该开源软件的类组织成 ** 个子系统，这些子系统之间的关系如图 2 所示。")
    d.hint("//说明：需要用文字详细描述各个包的作用")
    d.box("【图 2：包图】", 4.6)
    d.caption("图 2. 开源软件的包图")
    d.p("每个子系统包含了若干个类，这些类之间的关系如图 3、图 4 所示。")
    d.hint("//需要说清楚这些类之间的关系。")
    d.box("【图 3：**子系统的类图】", 4.4)
    d.caption("图 3. **子系统中的类图")
    d.box("【图 4：**子系统的类图】", 4.4)
    d.caption("图 4. **子系统中的类图")

    d.h2("1.3 软件功能与类间的对应关系")
    d.p("根据对开源软件代码的理解、标注和分析，软件功能与类之间的关系如表 1 所示。")
    d.table(["序号", "功能名称", "涉及的类", "涉及的类方法"],
            [["1", "新建便签", "类的名称", "createNewNote()"],
             ["2", "", "", ""],
             ["3", "", "", ""],
             ["…", "", "", ""]],
            [1.4, 4.0, 5.6, 5.4])
    d.caption("表 1. 软件功能与类间的关系")
    d.hint("//说明：涉及的类可能有多个，涉及类方法可能有多个。")

    d.h1("2. 开源软件的代码标注")
    d.p("小组对 *** 包中共 *** 类的代码进行了标注，标注的代码行数共有 *** 行。"
        "具体的，这些代码注释的分布如表 2 所示。")
    d.table(["序号", "包名称", "类名称", "标注的代码行数"],
            [["1", "", "类的名称", ""],
             ["2", "", "", ""],
             ["…", "", "", ""],
             ["合计", "** 个包", "** 个类", "** 行"]],
            [1.6, 5.2, 5.6, 4.0])
    d.caption("表 2. 代码标注分布")

    d.h1("3. 开源软件的维护")
    d.h2("3.1 维护的内容")
    d.p("对开源软件进行了如表 3 所示的维护，包括增加新的功能、修改代码缺陷等。")
    d.table(["序号", "维护类别", "名称", "描述"],
            [["1", "新增功能 / 修改缺陷", "功能/缺陷名称", "维护的细节描述"],
             ["2", "", "", ""],
             ["…", "", "", ""]],
            [1.6, 4.6, 4.4, 6.0])
    d.caption("表 3. 开源软件维护的要素")

    d.h2("3.2 开源软件维护所产生的设计")
    d.hint("//<说明为了维护，需要对哪些包、哪些类的设计进行调整，新增哪些类，"
           "并绘制维护后的包图与设计类图，用不同颜色标注修改与新增的类。>")
    d.box("【图 *：经维护后 ** 子系统的设计类图】", 4.6)
    d.caption("图 *. 经维护后 ** 子系统的设计类图")

    d.h2("3.3 维护代码数量及其质量情况")
    d.hint("//<描述编写与修改的代码量、这些维护代码的整体质量（注释、规范、"
           "SonarQube 分析情况等）。>")
    d.table(["序号", "维护类别", "名称", "受影响的代码行数"],
            [["1", "新增功能 / 修改缺陷", "功能/缺陷名称", "*** 行"],
             ["2", "", "", ""],
             ["合计", "*** 个", "*** 个", "*** 行"]],
            [1.6, 4.8, 5.0, 4.8])
    d.caption("表 4. 开源软件维护的代码分析")

    d.h2("3.4 维护后的软件原型")
    d.hint("//<描述维护后的软件原型，展示界面与操作流程，说明与原开源软件的差异。>")
    d.box("【图 *：经维护后 ** 功能的界面原型】", 4.6)
    d.caption("图 *. 经维护后 ** 开源软件 ** 功能的界面原型")

    d.h1("4. 实践收获和体会")
    d.hint("//<用文字描述阅读、分析和维护开源软件实践的收获与体会。>")
    d.p("收获 1：")
    d.p("收获 2：")
    d.p("……")
    d.p("问题 1：")
    d.p("问题 2：")
    d.p("……")
    return d.save("开源软件泛读标注和维护报告(模板).docx")


if __name__ == "__main__":
    build_quality_template()
    build_reading_template()
