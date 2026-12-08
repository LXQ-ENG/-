# -*- coding: utf-8 -*-
"""在《软件设计规格说明书》模板上填写内容（保持模板封面/变更历史/目录/样式）。"""
from __future__ import annotations

import copy
import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

WS = r"C:\Users\liaoxiangqiang\Documents\deepseek-harness\default-workspace"
TPL = os.path.join(WS, "sdd_tpl.docx")
OUT_DOCX = os.path.join(WS, "sds_tpl_built.docx")
OUT_MD = os.path.join(WS, "chaxu", "doc", "软件设计规格说明书.md")
DESIGN = r"C:\Users\liaoxiangqiang\Downloads\课程实践-第40组-奶茶系统\设计图"
SRS_IMG = r"C:\Users\liaoxiangqiang\Downloads\课程实践-第40组-奶茶系统\模型图"

FONT = "宋体"
BODY_SIZE = 10.5


def set_font(run, name=FONT, size=BODY_SIZE, bold=False):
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


class Filler:
    """在模板的某个段落之后依次插入内容。"""

    def __init__(self, doc):
        self.doc = doc
        self.cur = None
        self.md = []

    # ---------------- 基本块
    def _new_p(self, ref_p, style_name=None):
        ref_el = ref_p._p if hasattr(ref_p, "_p") else ref_p
        new_p = copy.deepcopy(ref_el)
        for child in list(new_p):
            if child.tag != qn("w:pPr"):
                new_p.remove(child)
        ref_el.addnext(new_p)
        from docx.text.paragraph import Paragraph
        p = Paragraph(new_p, self.doc)
        return p

    def para(self, ref, text, bold=False, indent=True, size=BODY_SIZE):
        p = self._new_p(ref)
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        if indent:
            p.paragraph_format.first_line_indent = Pt(21)
        set_font(p.add_run(text), FONT, size, bold)
        self.md += [text, ""]
        return p

    def bullets(self, ref, items):
        p = ref
        for it in items:
            p = self._new_p(p)
            p.paragraph_format.left_indent = Pt(24)
            p.paragraph_format.first_line_indent = Pt(-12)
            p.paragraph_format.line_spacing = 1.4
            p.paragraph_format.space_after = Pt(2)
            set_font(p.add_run("● " + it), FONT, BODY_SIZE)
            self.md.append("- " + it)
        self.md.append("")
        return p

    def image(self, ref, path, width_cm=15.0, caption=None):
        p = self._new_p(ref)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        p.add_run().add_picture(path, width=Cm(width_cm))
        if caption:
            cp = self._new_p(p)
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.space_after = Pt(8)
            set_font(cp.add_run(caption), FONT, 9, True)
            self.md += ["![%s]" % caption, ""]
            return cp
        return p

    def table(self, ref, headers, rows, widths, size=9):
        t = self.doc.add_table(rows=1, cols=len(headers))
        try:
            t.style = "Table Grid"
        except KeyError:
            # 模板里没有 Table Grid 样式，手动加边框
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
        ref_el = ref._p if hasattr(ref, "_p") else ref
        ref_el.addnext(t._tbl)

        def fill(cell, text, bold=False, head=False):
            cell.text = ""
            q = cell.paragraphs[0]
            q.paragraph_format.line_spacing = 1.15
            q.paragraph_format.space_before = Pt(1)
            q.paragraph_format.space_after = Pt(1)
            set_font(q.add_run(str(text)), FONT, size, bold)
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
        for i, w in enumerate(widths):
            for r in t.rows:
                r.cells[i].width = Cm(w)
            t.columns[i].width = Cm(w)
        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(2)
        spacer.paragraph_format.line_spacing = 1.0
        t._tbl.addnext(spacer._p)
        self.md.append("| " + " | ".join(headers) + " |")
        self.md.append("|" + "|".join(["---"] * len(headers)) + "|")
        for row in rows:
            self.md.append("| " + " | ".join(str(v) for v in row) + " |")
        self.md.append("")
        return spacer


# ---------------------------------------------------------------- 正文内容
def fill_sections(doc, f):
    def heading_para(text):
        for p in doc.paragraphs:
            if p.text.strip() == text:
                return p
        raise KeyError(text)

    def clear_placeholders(h):
        """删掉标题下方的 正文2 占位段。"""
        p = h._p.getnext()
        while p is not None:
            nxt = p.getnext()
            if p.tag != qn("w:p"):
                break
            from docx.text.paragraph import Paragraph
            para = Paragraph(p, doc)
            if para.style is not None and para.style.name.startswith("Heading"):
                break
            if para.style is not None and para.style.name == "正文2":
                p.getparent().remove(p)
            p = nxt

    def section(title, blocks):
        h = heading_para(title)
        clear_placeholders(h)
        cur = h
        for kind, payload in blocks:
            if kind == "p":
                cur = f.para(cur, payload)
            elif kind == "b":
                cur = f.bullets(cur, payload)
            elif kind == "img":
                cur = f.image(cur, *payload)
            elif kind == "table":
                cur = f.table(cur, *payload)

    # ---------------------------------------------------------- 1.1
    section("1.1 编写目的", [
        ("p", "本文档把《软件需求规格说明书》中的需求转化为可实施的设计方案，"
              "说明茶序系统的分层结构、模块职责、关键类与数据模型、界面与部署方式，"
              "作为编码、测试与后续维护的依据。"),
        ("p", "文档与代码保持一一对应：文中出现的模块名、类名、表名均可在仓库中直接找到；"
              "文中引用的图同时提供 PNG 与 Rational Rose 模型文件（doc/设计图、doc/Rose模型）。"),
    ])

    # ---------------------------------------------------------- 1.2
    section("1.2 读者对象", [
        ("b", ["开发人员：按 3.1~3.5 的模块划分与接口契约实现代码。",
               "测试人员：依据 3.3 的用例设计与 3.5 的数据模型设计测试用例。",
               "运维人员：依据 3.6 部署设计与《部署手册》完成上线。",
               "指导教师与评审：检查设计是否覆盖需求、是否合理且可扩展。"]),
    ])

    # ---------------------------------------------------------- 1.3
    section("1.3 软件项目概述", [
        ("p", "项目名称：茶序（ChaXu）智慧奶茶门店运营系统；简称：茶序；代号：CX-40。"),
        ("p", "用户单位：面向单店与 3~10 家门店的小型连锁奶茶品牌，以校园周边门店为试点。"),
        ("p", "开发单位：软件工程 2401 班第 40 组，共 5 人（廖向强、朱琪、张甜、于竹芳、雷梦婷）。"),
        ("p", "需求概述：系统以“制作队列”为中心，覆盖扫码点单、在线支付（模拟）、排队叫号、"
              "后厨制作协同、取餐核销、库存扣减与预警、会员与优惠券、多门店调拨、预约自提、"
              "报表与经营分析，并提供设备网关接入叫号屏、打印机与制茶机。"),
        ("table", (["类别", "要求"],
                   [["功能", "8 个功能点（F1~F8），主流程可完整走通"],
                    ["性能", "下单接口 P90 ≤ 500ms；菜单查询 P90 ≤ 100ms；单店 50 并发"],
                    ["可靠性", "断网时可继续叫号与打印，恢复后补传，不丢单"],
                    ["可维护", "零第三方依赖，单文件数据库，一键启动"],
                    ["规模", "代码量 ≥ 10000 行（tools/loc.py 校验）"]],
                   [3.0, 12.8])),
    ])

    # ---------------------------------------------------------- 1.4
    section("1.4 文档概述", [
        ("p", "全文共 3 章：第 1 章为引言，说明编写目的、读者、项目概况、术语与参考资料；"
              "第 2 章说明设计目标、原则与约束限制；第 3 章是主体，依次给出体系结构设计、"
              "用户界面设计、用例设计、类设计、数据设计与部署设计；文末附录给出需求与设计的追踪关系。"),
    ])

    # ---------------------------------------------------------- 1.5
    section("1.5 定义", [
        ("table", (["术语", "含义"],
                   [["分层架构", "表现层/接口层/领域服务层/基础设施层/数据层，上层依赖下层"],
                    ["工单（MakeTask）", "订单支付后拆出的制作任务，带序号与优先级"],
                    ["仓储（Repository）", "只负责数据读写、不含业务规则的对象"],
                    ["幂等", "同一请求重复执行，结果与执行一次相同"],
                    ["乐观并发", "以版本号比对代替加锁，冲突时登记而非覆盖"],
                    ["令牌桶", "按固定速率补充令牌的限流算法，允许短时突发"]],
                   [3.8, 12.0])),
    ])

    # ---------------------------------------------------------- 1.6
    section("1.6 参考资料", [
        ("table", (["序号", "资料名称", "说明"],
                   [["1", "《“茶序”软件系统的需求构思及描述》", "第一次迭代"],
                    ["2", "《茶序软件需求规格说明书》", "本设计的输入"],
                    ["3", "GB/T 8567—2006 计算机软件文档编制规范", "文档格式依据"],
                    ["4", "《软件设计规格说明书模板》", "课程提供"],
                    ["5", "仓库 docs/ARCHITECTURE.md 与源码", "设计与实现一致性依据"]],
                   [1.3, 9.0, 5.5])),
    ])

    # ---------------------------------------------------------- 2.1
    section("2.1 软件设计目标和原则", [
        ("p", "设计目标：一是让门店在高峰期“看得见进度”，顾客下单即知道要等多久；"
              "二是断网也能继续叫号与打印；三是同一套代码支撑单店与多门店两种形态；"
              "四是零第三方依赖，在教室电脑上一键运行。"),
        ("p", "为实现上述目标，遵循五条设计原则："),
        ("b", ["单一职责：接口层只做参数校验与路由，业务规则在领域服务，SQL 只在仓储层。",
               "依赖倒置：领域服务依赖仓储接口，换数据库只改仓储实现。",
               "显式状态机：订单与工单的状态迁移集中在少数函数内，禁止散落更新。",
               "失败可恢复：设备、通知、边缘同步全部走“队列 + 重试”，失败不阻塞主流程。",
               "可验证：每个设计决策都对应可执行的测试或健康检查项。"]),
    ])

    # ---------------------------------------------------------- 2.2
    section("2.2 软件设计的约束和限制", [
        ("table", (["约束项", "内容", "对设计的影响"],
                   [["运行环境", "Python 3.10+，Windows/Linux，单机 512MB 内存",
                     "不引入重量级框架，HTTP 服务用标准库"],
                    ["数据库", "SQLite 单文件（演示环境）",
                     "写操作串行化，避免长事务；预留仓储层便于换库"],
                    ["开发语言", "Python / JavaScript / HTML / CSS / SQL",
                     "前后端同仓，静态文件由同一服务托管"],
                    ["标准规范", "REST 风格、统一 JSON 返回体、HTTP 状态码语义",
                     "错误码集中在 dispatch 层处理"],
                    ["开发工具", "VS Code / 浏览器开发者工具 / unittest / 自研压测脚本",
                     "全部工具跨平台、无需授权"],
                    ["容量和性能", "单店 50 并发点单、日均 1500 单；P90 ≤ 500ms",
                     "令牌桶限流 + 索引 + 分页"],
                    ["安全", "口令 PBKDF2 加盐、令牌 HMAC 签名、敏感字段脱敏",
                     "鉴权在接口层统一处理"],
                    ["灵活配置", "数据库路径、签名密钥、端口、限流开关均可用环境变量覆盖",
                     "配置集中在环境变量，不写死在代码里"]],
                   [2.8, 7.4, 5.6])),
    ])

    # ---------------------------------------------------------- 3.1
    section("3.1 软件体系结构设计", [
        ("p", "系统采用五层结构，自上而下为表现层、接口层、领域服务层、基础设施层与数据层。"
              "依赖只能自上而下：下层不感知上层，因此设备网关、边缘同步可以在没有 Web 服务时独立运行。"),
        ("img", (os.path.join(DESIGN, "图3-1-架构分层图.png"), 15.4, "图 3-1  茶序系统分层架构")),
        ("table", (["层次", "职责", "主要模块", "不允许做什么"],
                   [["表现层", "页面渲染与交互", "11 个静态页面", "不直接拼 SQL、不做业务规则"],
                    ["接口层", "路由、参数校验、鉴权、限流、指标", "app.py 的 ROUTES 与 Handler", "不写业务分支"],
                    ["领域服务层", "业务规则与事务边界", "core/ 下订单、会员、券、支付等", "不直接操作 HTTP"],
                    ["基础设施层", "设备、边缘、遗留系统、任务、备份", "devices/ edge/ legacy/ jobs/", "不感知业务状态机"],
                    ["数据层", "表结构与索引", "db.py、sql/、各模块 SCHEMA", "不含业务判断"]],
                   [2.4, 5.2, 5.0, 3.4])),
        ("p", "关键设计决策："),
        ("b", ["订单状态机集中：PENDING → MAKING → READY → DONE，非法迁移抛业务异常，避免“到处改状态”。",
               "设备指令先写发件箱（device_outbox），由网关轮询下发，接口调用不依赖设备在线。",
               "券与积分作为支付成功后的副作用，放在订单事务提交之后，避免跨连接锁冲突。",
               "库存按配方扣减，扣减发生在工单完成时，而不是下单时，避免取消订单还要回滚库存。"]),
    ])

    # ---------------------------------------------------------- 3.2
    section("3.2 用户界面设计", [
        ("p", "前端共 11 个页面，按使用者分为顾客端、店员端、店长端三组。所有页面共用一套样式变量"
              "（主色 #0f766e、圆角 14px、字号 13–15px）；数据通过 fetch 轮询刷新，不需要前端构建工具。"),
        ("img", (os.path.join(DESIGN, "图3-2-页面跳转.png"), 15.2, "图 3-2  顾客端页面跳转")),
        ("table", (["页面", "路径", "核心交互", "刷新策略"],
                   [["点单页", "/", "选商品与口味、加入购物车、提交、支付", "门店信息 5s"],
                    ["取餐进度", "点单页内", "取餐号、前面几杯、预计时间", "订单 3s"],
                    ["会员中心", "/member.html", "注册/查询、等级进度、券包、领券", "操作后"],
                    ["预约自提", "/reserve.html", "选门店与时段、预约、取消", "操作后"],
                    ["后厨 KDS", "/kds.html", "开始/完成/加急", "3s"],
                    ["叫号屏", "/screen.html", "大字叫号、待取列表、核销输入", "2s"],
                    ["店长看板", "/admin.html", "今日指标、库存预警、补货", "5s"],
                    ["数据看板", "/dashboard.html", "时段/客单价/商品结构/复购率", "10s"],
                    ["门店调拨", "/stores.html", "创建调拨、审批、驳回", "5s"],
                    ["运维台", "/ops.html", "设备、冲突、审计、库存、对账", "5s"],
                    ["评价页", "/feedback.html", "五星评分、标签、文字评价", "8s"]],
                   [2.6, 4.2, 6.4, 2.4])),
        ("p", "界面约束：店员端按 10 寸平板设计，关键操作不超过两次点击；叫号屏采用深色底 + 大字，"
              "适合远距离观看；所有错误提示统一使用页面底部 toast，不弹阻塞式对话框。"),
    ])

    # ---------------------------------------------------------- 3.3
    section("3.3 用例设计", [
        ("p", "以“扫码点单”和“制作协同”两个核心用例说明设计。顺序图中的对象与设计类一一对应："
              "顾客 → 点单小程序 → OrderController → OrderService → PaymentService / TaskQueue。"),
        ("img", (os.path.join(SRS_IMG, "图3-2-顺序图-扫码点单.png"), 15.0, "图 3-3  用例「扫码点单」顺序图")),
        ("img", (os.path.join(SRS_IMG, "图3-3-顺序图-制作协同.png"), 15.0, "图 3-4  用例「制作协同」顺序图")),
        ("table", (["用例", "入口方法", "关键设计点", "异常处理"],
                   [["扫码点单", "OrderService.create_order", "校验原料可行性、算金额、锁内生成取餐号", "原料不足/商品不存在 → 400"],
                    ["在线支付", "OrderService.pay_order", "先提交订单再执行核销/积分/通知副作用", "重复支付 → 400"],
                    ["制作协同", "OrderService.finish_task", "完成即按配方扣减，全部完成转 READY", "工单状态非法 → 400"],
                    ["排队叫号", "OrderService.call_next", "取 READY 中序号最小的，写设备发件箱", "无待叫号 → 409"],
                    ["取餐核销", "OrderService.pickup", "按取餐号定位 READY 订单并置 DONE", "无效号 → 404"]],
                   [2.6, 5.4, 5.8, 3.2])),
    ])

    # ---------------------------------------------------------- 3.4
    section("3.4 类设计", [
        ("p", "设计类分为四组：Controller（路由与校验）、Service（业务规则）、Repository（数据访问）、"
              "Infrastructure（设备/报表/审计）。下图给出主要类的职责与依赖关系，"
              "对应的 Rose 模型见 doc/Rose模型/茶序-设计类图.mdl。"),
        ("img", (os.path.join(DESIGN, "图3-3-设计类图.png"), 15.4, "图 3-5  设计类图（控制器 · 服务 · 仓储）")),
        ("table", (["类", "可见性", "核心方法", "说明"],
                   [["OrderController", "public", "create / pay / detail / call / pickup", "只做参数校验与调用服务"],
                    ["OrderService", "public", "create_order / pay_order / finish_task", "持锁串行化写操作"],
                    ["TaskQueue", "public", "enqueue / next / ahead_cups", "维护工单序号与排队杯数"],
                    ["MemberService", "public", "register / add_spend / redeem_points", "等级与积分规则"],
                    ["CouponService", "public", "issue / validate / redeem / expire_scan", "券门槛与状态"],
                    ["PaymentService", "public", "create / confirm / refund / reconcile", "支付状态机与对账"],
                    ["OrderRepository", "package", "insert / update_status / find", "订单与明细读写"],
                    ["TaskRepository", "package", "insert / claim / finish / queue", "工单读写"],
                    ["InventoryRepository", "package", "deduct / alerts / set_stock", "原料与分店库存"],
                    ["DeviceGateway", "public", "enqueue / devices / command_line", "设备指令与注册表"],
                    ["ReportETL", "public", "build_daily / hourly / product", "日结与结构报表"],
                    ["AuditLog", "public", "log / query / high_risk", "操作审计"]],
                   [3.8, 1.8, 6.2, 4.0])),
    ])

    # ---------------------------------------------------------- 3.5
    section("3.5 数据设计", [
        ("p", "数据库共 28 张表，按域分为核心业务、设备与边缘、会员与券、支付与报表、门店与预约、"
              "评价与审计六组。所有表使用自增主键或业务主键，金额用 REAL、数量用 REAL/INTEGER，"
              "时间统一存字符串（YYYY-MM-DD HH:MM:SS），便于 SQLite 直接比较与切片。"),
        ("img", (os.path.join(DESIGN, "图3-5-ER图.png"), 15.4, "图 3-6  核心数据模型（ER 图）")),
        ("table", (["表名", "主键", "用途", "关键索引"],
                   [["orders", "order_id", "订单主表（状态、金额、取餐号、会员）", "created_at、member_id"],
                    ["order_items", "item_id", "订单明细（SKU、数量、口味）", "order_id"],
                    ["tasks", "task_id", "制作工单（序号、优先级、状态）", "status+seq_no"],
                    ["members", "member_id", "会员（等级、积分、累计消费）", "phone 唯一"],
                    ["coupons", "coupon_id", "券实例（状态、有效期、归属）", "member_id+status"],
                    ["payments / refunds", "payment_id", "支付单与退款记录", "order_id"],
                    ["stores / store_stock", "store_id(+material_id)", "门店与分店库存", "复合主键"],
                    ["transfers", "transfer_id", "跨店调拨单", "status"],
                    ["reservation_slots / reservations", "slot_id / reservation_id", "预约时段与预约", "store_id+start_at 唯一"],
                    ["feedback", "feedback_id", "评价（评分、标签）", "store_id+created_at"],
                    ["audit_log", "audit_id", "审计日志", "created_at、entity+entity_id"],
                    ["device_outbox / events", "cmd_id / event_id", "设备指令与事件", "status+target_type"]],
                   [4.6, 3.6, 5.8, 3.4])),
        ("p", "数据完整性：外键由应用层校验（SQLite 默认不强制）；券码、手机号、门店时段加唯一约束；"
              "订单金额与明细金额写入时校验一致；所有删除均为状态置位，不做物理删除。"),
    ])

    # ---------------------------------------------------------- 3.6
    section("3.6 部署设计", [
        ("p", "系统支持单机与容器两种部署。单机部署时一个 Python 进程同时提供 Web 与静态资源；"
              "容器部署时拆成 api、gateway、screen 三个容器，共用数据卷。"),
        ("img", (os.path.join(DESIGN, "图3-4-部署图.png"), 15.4, "图 3-7  部署图")),
        ("table", (["节点", "部署内容", "端口", "说明"],
                   [["云服务器", "chaxu-api（Web + 接口）", "8000", "对外提供 HTTPS 服务"],
                    ["云服务器", "chaxu-gateway（设备网关）", "9100", "与 api 共用数据卷"],
                    ["门店平板", "浏览器访问 KDS / 看板", "—", "门店局域网"],
                    ["门店网关", "本地缓存与断网续传", "—", "断网时保证叫号可用"],
                    ["顾客手机", "H5 页面", "—", "公网 HTTPS"]],
                   [3.2, 6.4, 2.2, 4.0])),
        ("p", "容错设计：网关掉线不影响叫号（门店侧继续本地叫号，恢复后补传）；数据库使用在线备份接口，"
              "每份备份带 SHA256 校验；服务提供 /api/health 与 /api/health/deep 两级探针。"),
    ])


# ---------------------------------------------------------------- 主流程
def main():
    doc = Document(TPL)

    # 1) 封面
    for p in doc.paragraphs:
        t = p.text.strip()
        if t.startswith("文档编号"):
            for r in p.runs:
                r.text = ""
            set_font(p.add_run("文档编号：茶序-40-SDS-1.0"), FONT, 10.5)
        elif t == "<项目名称>":
            for r in p.runs:
                r.text = ""
            set_font(p.add_run("茶序（ChaXu）智慧奶茶门店运营系统"), "黑体", 18, True)
        elif t.startswith("日期"):
            for r in p.runs:
                r.text = ""
            set_font(p.add_run("日期：2026-12-08　　编写小组：第 40 组"), FONT, 10.5)

    # 2) 变更历史
    hist = doc.tables[0]
    rows = [
        ["1", "2026-12-05", "廖向强", "搭建文档结构；完成 1 引言与 2 设计约束", "V0.1"],
        ["2", "2026-12-06", "朱琪", "完成 3.1 体系结构设计与 3.6 部署设计", "V0.2"],
        ["3", "2026-12-06", "张甜", "完成 3.2 用户界面设计与页面跳转模型", "V0.3"],
        ["4", "2026-12-07", "于竹芳", "完成 3.3 用例设计与 3.4 类设计", "V0.4"],
        ["5", "2026-12-07", "雷梦婷", "完成 3.5 数据设计，全文校对并补索引说明", "V0.5"],
        ["6", "2026-12-08", "廖向强", "按评审意见调整分层依赖与部署图，发布 V1.0", "V1.0"],
    ]
    for i, vals in enumerate(rows, start=1):
        for j, v in enumerate(vals):
            cell = hist.rows[i].cells[j]
            cell.text = ""
            q = cell.paragraphs[0]
            q.paragraph_format.line_spacing = 1.0
            q.paragraph_format.space_before = Pt(1)
            q.paragraph_format.space_after = Pt(1)
            set_font(q.add_run(v), FONT, 9)
    for row in list(hist.rows[len(rows) + 1:]):
        row._tr.getparent().remove(row._tr)

    # 3) 目录：替换成可更新的域
    toc_anchor = None
    for p in doc.paragraphs:
        if p.text.strip() == "目录":
            toc_anchor = p
            break
    toc_p = doc.add_paragraph()
    toc_anchor._p.addnext(toc_p._p)
    r1 = toc_p.add_run()
    b = OxmlElement("w:fldChar")
    b.set(qn("w:fldCharType"), "begin")
    r1._r.append(b)
    r2 = toc_p.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = ' TOC \\o "1-3" \\h \\z \\u '
    r2._r.append(instr)
    r3 = toc_p.add_run()
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    r3._r.append(sep)
    r4 = toc_p.add_run("（打开文档后按 Ctrl+A 再按 F9 更新目录）")
    set_font(r4, FONT, 10)
    r5 = toc_p.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    r5._r.append(end)

    settings = doc.settings.element
    if settings.find(qn("w:updateFields")) is None:
        uf = OxmlElement("w:updateFields")
        uf.set(qn("w:val"), "true")
        settings.append(uf)

    # 4) 填写正文
    f = Filler(doc)
    fill_sections(doc, f)

    os.makedirs(os.path.dirname(OUT_DOCX), exist_ok=True)
    doc.save(OUT_DOCX)
    print("saved:", OUT_DOCX)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("# 茶序 · 软件设计规格说明书\n\n")
        fh.write("版本 V1.0 ｜ 第 40 组 ｜ 2026-12-08\n\n")
        fh.write("\n".join(f.md))
    print("saved:", OUT_MD)


if __name__ == "__main__":
    main()
