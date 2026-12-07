# -*- coding: utf-8 -*-
"""设计阶段图：架构分层、页面跳转、设计类图、部署图、ER 图。"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

OUT = r"C:\Users\liaoxiangqiang\Downloads\课程实践-第40组-奶茶系统\设计图"
os.makedirs(OUT, exist_ok=True)
S = 2
INK = (28, 32, 38)
LINE = (70, 76, 84)
MUTED = (110, 116, 124)
FONT = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"

C_UI = (232, 242, 252)
C_SVC = (235, 246, 238)
C_DOM = (255, 247, 230)
C_DATA = (243, 238, 250)
C_HW = (240, 240, 240)


def font(sz, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, int(sz * S))


class C:
    def __init__(self, w, h, bg="white"):
        self.w, self.h = w, h
        self.im = Image.new("RGB", (w * S, h * S), bg)
        self.d = ImageDraw.Draw(self.im)

    def text(self, xy, s, sz=13, bold=False, fill=INK, anchor="la"):
        self.d.multiline_text((xy[0] * S, xy[1] * S), s, font=font(sz, bold),
                              fill=fill, anchor=anchor, align="center", spacing=5 * S)

    def rect(self, x, y, w, h, fill=None, outline=LINE, width=1.6, radius=8):
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S],
                                 radius=radius * S, fill=fill, outline=outline,
                                 width=max(1, int(width * S)))

    def ellipse(self, x, y, w, h, fill=None):
        self.d.ellipse([x * S, y * S, (x + w) * S, (y + h) * S], fill=fill,
                       outline=LINE, width=max(1, int(1.6 * S)))

    def line(self, pts, width=1.6, dash=None, color=LINE):
        pts = [(p[0] * S, p[1] * S) for p in pts]
        if not dash:
            self.d.line(pts, fill=color, width=max(1, int(width * S)), joint="curve")
            return
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dist = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
            a = 0.0
            while dist and a < dist:
                b = min(a + dash[0] * S, dist)
                t1, t2 = a / dist, b / dist
                self.d.line([(x1 + (x2 - x1) * t1, y1 + (y2 - y1) * t1),
                             (x1 + (x2 - x1) * t2, y1 + (y2 - y1) * t2)],
                            fill=color, width=max(1, int(width * S)))
                a += (dash[0] + dash[1]) * S

    def arrow(self, p1, p2, size=8, color=LINE, both=False):
        import math
        self.line([p1, p2], color=color)
        ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
        h = size * S
        self.d.polygon([(p2[0] * S, p2[1] * S),
                        (p2[0] * S - h * math.cos(ang - 0.4), p2[1] * S - h * math.sin(ang - 0.4)),
                        (p2[0] * S - h * math.cos(ang + 0.4), p2[1] * S - h * math.sin(ang + 0.4))],
                       fill=color)
        if both:
            ang2 = ang + math.pi
            self.d.polygon([(p1[0] * S, p1[1] * S),
                            (p1[0] * S - h * math.cos(ang2 - 0.4), p1[1] * S - h * math.sin(ang2 - 0.4)),
                            (p1[0] * S - h * math.cos(ang2 + 0.4), p1[1] * S - h * math.sin(ang2 + 0.4))],
                           fill=color)

    def save(self, name):
        self.im.resize((self.w, self.h), Image.LANCZOS).save(
            os.path.join(OUT, name), dpi=(220, 220))
        print("saved", name)


# ------------------------------------------------------------------ 架构分层
def architecture():
    c = C(1240, 860)
    c.text((620, 24), "图 3-1  茶序系统分层架构", 17, True, INK, "ma")

    layers = [
        ("表现层（11 个页面）", C_UI, [
            "顾客点单", "会员中心", "预约自提", "后厨 KDS", "叫号屏",
            "店长看板", "数据看板", "门店调拨", "运维台", "评价页"]),
        ("接口层（HTTP 路由 + 鉴权 + 限流）", (238, 244, 251), [
            "ROUTES 30+", "错误码统一", "RBAC 令牌", "令牌桶限流", "指标采集中间件"]),
        ("领域服务层", C_SVC, [
            "订单/工单", "库存", "会员", "优惠券", "支付对账",
            "门店调拨", "预约", "通知", "评价", "报表 ETL", "分析"]),
        ("基础设施层", C_DOM, [
            "设备网关(TCP)", "边缘同步", "遗留 POS 适配", "定时任务",
            "备份/导出", "健康检查", "版本信息"]),
        ("数据层", C_DATA, [
            "SQLite（28 张表）", "SQL 视图(6)", "迁移脚本", "审计日志", "指标快照"]),
    ]
    y = 70
    for name, color, boxes in layers:
        h = 118
        c.rect(40, y, 1160, h, fill=color, radius=10)
        c.text((56, y + 8), name, 13.5, True, INK)
        n = len(boxes)
        bw = min(150, (1120 - (n - 1) * 8) / n)
        x = 56
        for b in boxes:
            c.rect(x, y + 40, bw, 56, fill="white", radius=6, width=1.2)
            c.text((x + bw / 2, y + 68), b, 11, False, INK, "mm")
            x += bw + 8
        y += h + 16

    # 层间箭头
    for i in range(4):
        yy = 70 + (118 + 16) * i + 118
        c.arrow((620, yy + 2), (620, yy + 14))
    c.text((640, 800), "依赖方向：上层依赖下层；下层不感知上层（设备/边缘可独立运行）",
           11, False, MUTED)
    c.save("图3-1-架构分层图.png")


# ------------------------------------------------------------------ 页面跳转
def page_flow():
    c = C(1200, 620)
    c.text((600, 20), "图 3-2  顾客端页面跳转", 17, True, INK, "ma")

    def box(x, y, text, w=150, h=52, color=C_UI):
        c.rect(x, y, w, h, fill=color, radius=10)
        c.text((x + w / 2, y + h / 2), text, 12, True, INK, "mm")
        return (x + w / 2, y + h / 2, x, y, w, h)

    home = box(60, 60, "点单页 /")
    cart = box(60, 190, "提交订单\n（生成取餐号）", 150, 64)
    pay = box(60, 330, "支付（模拟）")
    prog = box(300, 330, "取餐进度")
    done = box(300, 450, "已取餐")
    member = box(560, 60, "会员中心 /member")
    coupon = box(560, 190, "我的券包")
    reserve = box(800, 60, "预约自提 /reserve")
    kds = box(800, 190, "后厨 KDS", color=C_SVC)
    screen = box(800, 330, "叫号屏", color=C_SVC)

    c.arrow((135, 112), (135, 190))
    c.arrow((135, 254), (135, 330))
    c.arrow((210, 356), (300, 356))
    c.arrow((375, 382), (375, 450))
    c.arrow((210, 86), (560, 86))
    c.arrow((635, 112), (635, 190))
    c.arrow((710, 86), (800, 86))
    c.arrow((800, 216), (http := 800, 216))
    c.arrow((875, 112), (875, 190))
    c.arrow((875, 242), (875, 330))
    c.arrow((360, 86), (560, 86))

    c.text((240, 150), "选商品/口味", 10.5, False, MUTED)
    c.text((150, 290), "支付结果回调", 10.5, False, MUTED)
    c.text((420, 340), "轮询订单状态", 10.5, False, MUTED)
    c.text((640, 140), "手机号注册/查询", 10.5, False, MUTED)
    c.text((880, 140), "选门店+时段", 10.5, False, MUTED)
    c.save("图3-2-页面跳转.png")


# ------------------------------------------------------------------ 设计类图
def design_classes():
    c = C(1240, 900)
    c.text((620, 20), "图 3-3  设计类图（控制器 · 服务 · 仓储）", 16, True, INK, "ma")

    def cls(x, y, w, name, rows, color, hh=30, rh=19):
        h = hh + len(rows) * rh + 8
        c.rect(x, y, w, hh, fill=color, radius=4)
        c.text((x + w / 2, y + hh / 2), name, 11.5, True, INK, "mm")
        c.rect(x, y + hh, w, h - hh, fill="white", radius=0)
        yy = y + hh + 5
        for r in rows:
            c.text((x + 6, yy), r, 9.5, False, INK)
            yy += rh
        return {"x": x, "y": y, "w": w, "h": h, "cx": x + w / 2,
                "cy": y + h / 2, "b": y + h, "r": x + w}

    s1 = cls(40, 70, 250, "OrderController", [
        "+ create(body): JSON", "+ pay(id): JSON", "+ detail(id): JSON",
        "+ call(): JSON", "+ pickup(no): JSON"], C_UI)
    s2 = cls(40, 300, 250, "OrderService", [
        "- lock: RLock", "+ create_order(items)", "+ pay_order(id)",
        "+ finish_task(id)", "+ eta_minutes()"], C_SVC)
    s3 = cls(40, 540, 250, "TaskQueue", [
        "+ enqueue(order_id): task", "+ next(): task",
        "+ ahead_cups(order_id): int"], C_SVC)
    m1 = cls(360, 70, 250, "MemberService", [
        "+ register(phone)", "+ add_spend(id, amount)",
        "+ redeem_points(id, points)", "+ level_of(spent)"], C_SVC)
    m2 = cls(360, 300, 250, "CouponService", [
        "+ issue(tpl, member)", "+ validate(code, amount)",
        "+ redeem(code, order)", "+ expire_scan()"], C_SVC)
    m3 = cls(360, 540, 250, "PaymentService", [
        "+ create(order, amount)", "+ confirm(id, txn)",
        "+ refund(id, amount)", "+ reconcile(channel, date)"], C_SVC)
    d1 = cls(680, 70, 250, "OrderRepository", [
        "+ insert(order)", "+ update_status(id, s)",
        "+ find(id)", "+ list_by_date(d)"], C_DATA)
    d2 = cls(680, 300, 250, "TaskRepository", [
        "+ insert(task)", "+ claim(id)", "+ finish(id)",
        "+ queue(): list"], C_DATA)
    d3 = cls(680, 540, 250, "InventoryRepository", [
        "+ deduct(sku, qty)", "+ alerts()",
        "+ set_stock(store, mat, qty)"], C_DATA)
    x1 = cls(1000, 70, 210, "DeviceGateway", [
        "+ enqueue(type, payload)", "+ devices()",
        "+ command_line(cmd)"], C_HW)
    x2 = cls(1000, 300, 210, "ReportETL", [
        "+ build_daily(date)", "+ build_hourly(date)",
        "+ build_product(date)"], C_HW)
    x3 = cls(1000, 540, 210, "AuditLog", [
        "+ log(...)", "+ query(filters)",
        "+ high_risk()"], C_HW)

    def link(a, b, mid=None):
        c.arrow((a["r"], a["cy"]), (b["x"], b["cy"]))

    link(s1, s2)
    link(s2, d1)
    link(s2, s3)
    link(s3, d2)
    link(m1, d3)
    link(m2, d3)
    link(m3, d1)
    c.arrow((290, 560), (360, 560))
    c.arrow((610, 380), (680, 380))
    c.arrow((930, 110), (1000, 110))
    c.arrow((930, 570), (1000, 570))
    c.text((760, 820), "实线箭头：调用 / 依赖；Controller 只做参数校验与路由，业务在 Service，持久化在 Repository",
           10.5, False, MUTED, "ma")
    c.save("图3-3-设计类图.png")


# ------------------------------------------------------------------ 部署图
def deployment():
    c = C(1200, 700)
    c.text((600, 20), "图 3-4  部署图", 17, True, INK, "ma")

    # 云端
    c.rect(60, 70, 480, 300, fill=(246, 250, 255), radius=12)
    c.text((80, 82), "云服务器（Docker）", 13, True, INK)
    c.rect(100, 120, 180, 90, fill="white", radius=8)
    c.text((190, 155), "chaxu-api\n:8000", 12, True, INK, "mm")
    c.rect(320, 120, 180, 90, fill="white", radius=8)
    c.text((410, 155), "chaxu-gateway\n:9100", 12, True, INK, "mm")
    c.rect(100, 250, 400, 90, fill=C_DATA, radius=8)
    c.text((300, 285), "数据卷 chaxu-data\nSQLite + 备份", 12, True, INK, "mm")

    # 门店
    c.rect(620, 70, 520, 300, fill=(250, 250, 246), radius=12)
    c.text((640, 82), "门店局域网", 13, True, INK)
    for i, (name, x) in enumerate([("门店平板\n(店员)", 660), ("后厨一体机\n(KDS)", 800),
                                   ("叫号显示屏", 940)]):
        c.rect(x, 120, 120, 80, fill="white", radius=8)
        c.text((x + 60, 160), name, 11, True, INK, "mm")
    c.rect(660, 250, 300, 80, fill="white", radius=8)
    c.text((810, 290), "门店网关（缓存 + 断网续传）", 11, True, INK, "mm")
    c.rect(990, 250, 120, 80, fill="white", radius=8)
    c.text((1050, 290), "打印机\n制茶机", 11, True, INK, "mm")

    # 顾客
    c.rect(60, 430, 200, 140, fill=(255, 250, 240), radius=12)
    c.text((160, 470), "顾客手机\n（小程序/H5）", 12, True, INK, "mm")

    # 外部
    c.rect(900, 430, 240, 140, fill=(245, 245, 250), radius=12)
    c.text((1020, 470), "微信支付\n（模拟/沙箱）", 12, True, INK, "mm")

    c.arrow((260, 500), (100, 500))
    c.line([(160, 430), (160, 300)])
    c.arrow((160, 300), (300, 300))
    c.arrow((300, 500), (660, 500))
    c.line([(660, 500), (660, 340)])
    c.arrow((660, 340), (810, 340))
    c.arrow((300, 240), (620, 240))
    c.arrow((1140, 500), (580, 260))

    c.text((600, 620), "HTTPS 走公网；门店内设备走局域网；断网时门店网关本地缓存，恢复后补传",
           11, False, MUTED, "ma")
    c.save("图3-4-部署图.png")


# ------------------------------------------------------------------ ER 图
def er_diagram():
    c = C(1240, 820)
    c.text((620, 18), "图 3-5  核心数据模型（ER 图）", 16, True, INK, "ma")

    def ent(x, y, name, cols, color=C_DATA, w=210):
        c.rect(x, y, w, 28, fill=color, radius=4)
        c.text((x + w / 2, y + 14), name, 11.5, True, INK, "mm")
        yy = y + 28
        for col in cols:
            c.rect(x, yy, w, 22, fill="white", radius=0, width=1.1)
            c.text((x + 6, yy + 11), col, 9.5, False, INK, "lm")
            yy += 22
        return {"x": x, "y": y, "w": w, "h": yy - y, "cx": x + w / 2,
                "cy": y + (yy - y) / 2, "r": x + w, "b": yy}

    orders = ent(40, 60, "orders 订单", [
        "PK order_id", "pickup_no", "status", "amount", "member_id", "created_at"])
    items = ent(40, 280, "order_items 订单项", [
        "PK item_id", "FK order_id", "sku", "qty", "sugar / ice"])
    tasks = ent(40, 500, "tasks 制作工单", [
        "PK task_id", "FK order_id", "seq_no / priority", "status"])
    members = ent(360, 60, "members 会员", [
        "PK member_id", "phone", "level / points", "total_spent"])
    coupons = ent(360, 280, "coupons 券", [
        "PK coupon_id", "code", "FK member_id", "status / expire_at"])
    pays = ent(360, 500, "payments 支付单", [
        "PK payment_id", "FK order_id", "channel / amount", "status / refunded"])
    stores = ent(680, 60, "stores 门店", [
        "PK store_id", "name / region", "capacity / status"])
    stock = ent(680, 280, "store_stock 分店库存", [
        "PK store_id + material_id", "qty"])
    mat = ent(680, 500, "materials 原料", [
        "PK material_id", "name / unit", "stock_qty / safety_qty"])
    audit = ent(1000, 60, "audit_log 审计", [
        "PK audit_id", "actor / action", "entity / before / after"])
    feed = ent(1000, 280, "feedback 评价", [
        "PK feedback_id", "FK order_id", "rating / tags"])
    resv = ent(1000, 500, "reservations 预约", [
        "PK reservation_id", "FK member_id", "slot_id / status"])

    c.arrow((orders["r"], orders["y"] + 50), (items["cx"], items["y"]))
    c.arrow((orders["r"], orders["y"] + 50), (tasks["cx"], tasks["y"]))
    c.arrow((orders["r"], orders["cy"]), (members["x"], orders["cy"]))
    c.arrow((orders["r"], orders["b"] - 20), (pays["x"], pays["cy"]))
    c.arrow((members["r"], members["cy"]), (coupons["x"], members["cy"]))
    c.arrow((stores["r"], stores["cy"]), (audit["x"], stores["cy"]))
    c.line([(stock["cx"], stock["y"]), (stock["cx"], stock["b"])], dash=(6, 4))
    c.line([(mat["cx"], mat["y"]), (mat["cx"], mat["b"])], dash=(6, 4))
    c.text((620, 760), "实线：外键关联；虚线：同表上下边界（此处仅示意实体位置）",
           10.5, False, MUTED, "ma")
    c.save("图3-5-ER图.png")


if __name__ == "__main__":
    architecture()
    page_flow()
    design_classes()
    deployment()
    er_diagram()
