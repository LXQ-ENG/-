# -*- coding: utf-8 -*-
"""把茶序的几张图导出成 Rational Rose 可打开的 .mdl（Petal 文本格式）。

做法：复用本机已验证可打开的 Rose Petal 模板（用例图 / 顺序图 / 类图 / 部署图），
只替换其中的“图元数据”块，再调用原生成器输出 .mdl。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

WS = r"C:\Users\liaoxiangqiang\Documents\deepseek-harness\default-workspace"
OUT_DIR = r"C:\Users\liaoxiangqiang\Downloads\课程实践-第40组-奶茶系统\Rose模型"
PY = sys.executable

TEMPLATES = {
    "uc": os.path.join(WS, "make_uc2_mdl.py"),
    "seq": os.path.join(WS, "make_seq2_mdl.py"),
    "class": os.path.join(WS, "make_class_mdl.py"),
    "deploy": os.path.join(WS, "make_lab6_mdl.py"),
}

# ---------------------------------------------------------------- 图元数据
UC_ACTORS = [
    ("顾客", 200, 260),
    ("门店店员", 200, 720),
    ("后厨制茶师", 200, 1180),
    ("店长", 1800, 720),
]

UC_USECASES = [
    ("扫码点单", 980, 200),
    ("在线支付", 980, 430),
    ("排队叫号", 980, 660),
    ("制作协同", 980, 890),
    ("取餐核销", 980, 1120),
    ("会员与优惠", 1520, 320),
    ("库存预警", 1520, 550),
    ("跨店调配", 1520, 780),
    ("经营看板", 1520, 1010),
]

UC_LINKS = [
    ("顾客", "扫码点单"),
    ("顾客", "在线支付"),
    ("顾客", "排队叫号"),
    ("门店店员", "排队叫号"),
    ("门店店员", "取餐核销"),
    ("后厨制茶师", "制作协同"),
    ("后厨制茶师", "库存预警"),
    ("店长", "跨店调配"),
    ("店长", "经营看板"),
    ("店长", "会员与优惠"),
]

SEQ_DIAGRAMS = [{
    "title": "扫码点单",
    "lanes": [("顾客", 290, True), (":点单小程序", 560, False),
              (":订单服务", 860, False), (":支付网关", 1150, False),
              (":制作队列", 1420, False)],
    "messages": [
        (0, 1, 150, "1: 扫码进入门店、选商品与口味", False),
        (1, 2, 205, "2: 提交订单(门店, 商品, 口味)", False),
        (2, 2, 258, "3: 生成订单号并冻结杯量", False),
        (2, 3, 320, "4: 发起支付(金额, 订单号)", False),
        (3, 1, 372, "5: 返回支付二维码", True),
        (0, 3, 430, "6: 扫码支付", False),
        (3, 2, 482, "7: 支付结果回调", False),
        (2, 4, 540, "8: 创建制作工单(优先级, 序号)", False),
        (2, 1, 600, "9: 返回取餐号与预计等待时间", True),
    ],
}]

CLASSES = [
    {"name": "OrderController", "x": 80, "y": 80, "w": 300,
     "attrs": [("routes", "List", "Private")],
     "ops": [("create", "JSON", [("body", "Map")]),
             ("pay", "JSON", [("id", "int")]),
             ("pickup", "JSON", [("pickupNo", "String")])]},
    {"name": "OrderService", "x": 80, "y": 360, "w": 300,
     "attrs": [("lock", "RLock", "Private")],
     "ops": [("create_order", "Order", [("items", "List")]),
             ("pay_order", "Task", [("orderId", "int")]),
             ("finish_task", "void", [("taskId", "int")])]},
    {"name": "TaskQueue", "x": 80, "y": 620, "w": 300,
     "attrs": [("seq", "int", "Private")],
     "ops": [("enqueue", "Task", [("orderId", "int")]),
             ("ahead_cups", "int", [("orderId", "int")])]},
    {"name": "MemberService", "x": 460, "y": 80, "w": 300,
     "attrs": [("levels", "Map", "Private")],
     "ops": [("register", "Member", [("phone", "String")]),
             ("add_spend", "Member", [("id", "int"), ("amount", "double")]),
             ("redeem_points", "Member", [("id", "int"), ("points", "int")])]},
    {"name": "CouponService", "x": 460, "y": 360, "w": 300,
     "attrs": [],
     "ops": [("issue", "Coupon", [("tpl", "String"), ("member", "int")]),
             ("validate", "Result", [("code", "String"), ("amount", "double")]),
             ("redeem", "Coupon", [("code", "String"), ("orderId", "int")])]},
    {"name": "PaymentService", "x": 460, "y": 620, "w": 300,
     "attrs": [],
     "ops": [("create", "Payment", [("orderId", "int"), ("amount", "double")]),
             ("confirm", "Payment", [("id", "int"), ("txn", "String")]),
             ("refund", "Payment", [("id", "int"), ("amount", "double")])]},
    {"name": "OrderRepository", "x": 840, "y": 80, "w": 300,
     "attrs": [],
     "ops": [("insert", "int", [("order", "Order")]),
             ("update_status", "void", [("id", "int"), ("status", "String")]),
             ("find", "Order", [("id", "int")])]},
    {"name": "TaskRepository", "x": 840, "y": 360, "w": 300,
     "attrs": [],
     "ops": [("insert", "int", [("task", "Task")]),
             ("claim", "Task", [("id", "int")]),
             ("queue", "List", [])]},
    {"name": "InventoryRepository", "x": 840, "y": 620, "w": 300,
     "attrs": [],
     "ops": [("deduct", "void", [("sku", "String"), ("qty", "int")]),
             ("alerts", "List", []),
             ("set_stock", "void", [("store", "String"), ("mat", "String"),
                                    ("qty", "double")])]},
    {"name": "DeviceGateway", "x": 1220, "y": 80, "w": 300,
     "attrs": [("outbox", "Table", "Private")],
     "ops": [("enqueue", "int", [("type", "String"), ("payload", "String")]),
             ("devices", "List", [])]},
    {"name": "ReportETL", "x": 1220, "y": 360, "w": 300,
     "attrs": [],
     "ops": [("build_daily", "Report", [("date", "String")]),
             ("build_product", "List", [("date", "String")])]},
    {"name": "AuditLog", "x": 1220, "y": 620, "w": 300,
     "attrs": [],
     "ops": [("log", "void", [("action", "String"), ("entity", "String")]),
             ("query", "List", [("filters", "Map")])]},
]

CLASS_LINKS = [
    ("OrderController", "OrderService", "1", "1", "调用"),
    ("OrderService", "OrderRepository", "1", "1", "读写"),
    ("OrderService", "TaskQueue", "1", "1", "入队"),
    ("TaskQueue", "TaskRepository", "1", "1", "持久化"),
    ("MemberService", "InventoryRepository", "1", "1", "扣减"),
    ("PaymentService", "OrderRepository", "1", "1", "回写状态"),
    ("OrderService", "DeviceGateway", "1", "1", "下发指令"),
    ("ReportETL", "TaskRepository", "1", "1", "统计"),
]

DEPLOY_NODES = [
    ("顾客手机", 70, 150, 240, 150, ["H5 / 小程序"]),
    ("云服务器", 560, 80, 300, 190, ["chaxu-api", "chaxu-gateway"]),
    ("门店网关", 560, 380, 300, 160, ["本地缓存", "断网续传"]),
    ("门店设备", 980, 380, 280, 160, ["KDS", "叫号屏", "打印机"]),
    ("数据卷", 980, 120, 280, 160, ["SQLite", "备份"]),
]
DEPLOY_LINKS = [(0, 1), (1, 2), (2, 3), (1, 4)]


# ---------------------------------------------------------------- 工具
def replace_block(src: str, name: str, new_body: str) -> str:
    """把 `NAME = [ ... ]` 整块替换成 NAME = <new_body>。"""
    start = src.find("%s = [" % name)
    if start < 0:
        raise SystemExit("找不到块: %s" % name)
    i = src.find("[", start)
    depth = 0
    end = None
    for j in range(i, len(src)):
        if src[j] == "[":
            depth += 1
        elif src[j] == "]":
            depth -= 1
            if depth == 0:
                end = j + 1
                break
    if end is None:
        raise SystemExit("块未闭合: %s" % name)
    return src[:start] + "%s = %s" % (name, new_body) + src[end:]


def py_literal(value) -> str:
    import pprint
    return pprint.pformat(value, width=100, sort_dicts=False)


def build(kind, replacements, out_name, env_extra=None):
    src_path = TEMPLATES[kind]
    with open(src_path, encoding="utf-8") as f:
        src = f.read()
    for name, body in replacements.items():
        src = replace_block(src, name, py_literal(body))

    os.makedirs(OUT_DIR, exist_ok=True)
    target = os.path.join(OUT_DIR, out_name)
    tmp = os.path.join(tempfile.gettempdir(), "rose_%s.py" % kind)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(src)

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.update({"UC_OUT": target, "SEQ_OUT": target, "CLASS_OUT": target,
                "L6_OUT": target, "L6_PART": "deploy", "L6_CONN": "1"})
    env.update(env_extra or {})
    out = subprocess.run([PY, tmp], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env=env)
    print("[%s] %s" % (kind, (out.stdout or "").strip() or out.stderr.strip()[:300]))
    if os.path.exists(target):
        print("      ->", target, os.path.getsize(target), "B")
    else:
        # 有些生成器把输出写死在脚本目录，按返回信息里的路径兜底拷贝
        m = re.search(r"wrote (\S+\.mdl)", out.stdout or "")
        if m and os.path.exists(m.group(1)):
            import shutil
            shutil.copy2(m.group(1), target)
            print("      ->", target, os.path.getsize(target), "B")
    return target


def main():
    build("uc", {"ACTORS": UC_ACTORS, "USECASES": UC_USECASES,
                 "LINKS": UC_LINKS}, "茶序-用例图.mdl", {"NO_GEN": "1"})
    build("seq", {"DIAGRAMS": SEQ_DIAGRAMS}, "茶序-扫码点单-顺序图.mdl")
    build("class", {"CLASSES": CLASSES, "LINKS": CLASS_LINKS},
          "茶序-设计类图.mdl")
    build("deploy", {"NODES": DEPLOY_NODES, "NODE_LINKS": DEPLOY_LINKS,
                     "PACKAGES": [], "COMPONENTS": [], "COMP_LINKS": []},
          "茶序-部署图.mdl")
    print("\n输出目录:", OUT_DIR)


if __name__ == "__main__":
    main()
