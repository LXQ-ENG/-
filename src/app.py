"""ChaXu (茶序) demo server:零依赖，仅用 Python 标准库。

启动:  python app.py [--port 8000]
打开:  http://127.0.0.1:8000/          顾客点单
       http://127.0.0.1:8000/kds.html  后厨 KDS
       http://127.0.0.1:8000/screen.html 叫号屏
       http://127.0.0.1:8000/admin.html  店长看板
"""
import json
import os
import re
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import db

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
LOCK = threading.RLock()   # 可重入：dispatch 已加锁，业务函数内部还会再加一次

STATUS_CN = {
    "PENDING": "待支付", "MAKING": "制作中", "READY": "待取餐",
    "DONE": "已完成", "CANCELLED": "已取消",
}


# --------------------------------------------------------------------- 工具
def bad(msg, code=400):
    raise ApiError(msg, code)


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg = msg
        self.code = code


def rowdict(row):
    return dict(row) if row is not None else None


def eta_seconds(conn, ahead_cups):
    per = int(db.get_setting(conn, "avg_make_seconds", "45"))
    return ahead_cups * per


# --------------------------------------------------------------------- 业务
def menu():
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT sku,name,price,category FROM products WHERE enabled=1 "
            "ORDER BY category, sku").fetchall()
        out = []
        for r in rows:
            out.append({"sku": r["sku"], "name": r["name"], "price": r["price"],
                        "category": r["category"],
                        "available": can_make(conn, r["sku"], 1)})
        return {"ok": True, "products": out}
    finally:
        conn.close()


def can_make(conn, sku, qty):
    rows = conn.execute(
        "SELECT r.material_id, r.qty, m.stock_qty FROM recipe r "
        "JOIN materials m ON m.material_id=r.material_id WHERE r.sku=?",
        (sku,)).fetchall()
    if not rows:
        return False
    return all(m["stock_qty"] >= r["qty"] * qty for m in rows for r in [m])


def store_info():
    conn = db.connect()
    try:
        queued = conn.execute("SELECT COUNT(*) c FROM tasks WHERE status IN "
                              "('QUEUED','MAKING')").fetchone()["c"]
        return {"ok": True, "store": db.get_setting(conn, "store_name"),
                "hours": db.get_setting(conn, "business_hours"),
                "queue_cups": queued,
                "eta_minutes": round(eta_seconds(conn, queued) / 60)}
    finally:
        conn.close()


def create_order(payload):
    items = payload.get("items") or []
    if not items:
        bad("购物车为空")
    conn = db.connect()
    try:
        with LOCK:
            total = 0.0
            detail = []
            for it in items:
                sku = it.get("sku")
                qty = int(it.get("qty", 1))
                if qty <= 0:
                    bad("数量必须大于 0")
                p = conn.execute("SELECT * FROM products WHERE sku=? AND enabled=1",
                                 (sku,)).fetchone()
                if p is None:
                    bad("商品不存在: %s" % sku)
                if not can_make(conn, sku, qty):
                    bad("原料不足，暂时无法制作: %s" % p["name"])
                total += p["price"] * qty
                detail.append((sku, qty, it.get("sugar", "半糖"),
                               it.get("ice", "少冰"), it.get("toppings", "")))
            pickup = db.next_pickup_no(conn)
            member_id = payload.get("member_id")
            discount = 0.0
            coupon_code = (payload.get("coupon_code") or "").strip()
            if coupon_code:
                from core import coupons
                ok, reason, discount = coupons.validate(
                    coupon_code, member_id, total)
                if not ok:
                    bad(reason)
            amount = round(max(0.0, total - discount), 2)
            cur = conn.execute(
                "INSERT INTO orders(pickup_no,channel,status,amount,created_at,"
                "member_id,discount) VALUES(?,?,?,?,?,?,?)",
                (pickup, payload.get("channel", "miniapp"), "PENDING", amount,
                 db.now(), member_id, discount))
            oid = cur.lastrowid
            if coupon_code:
                conn.execute(
                    "INSERT INTO order_coupons(order_id,code,discount,created_at)"
                    " VALUES(?,?,?,?)", (oid, coupon_code, discount, db.now()))
            conn.executemany(
                "INSERT INTO order_items(order_id,sku,qty,sugar,ice,toppings)"
                " VALUES(?,?,?,?,?,?)",
                [(oid, s, q, su, ic, tp) for (s, q, su, ic, tp) in detail])
            conn.commit()
            ahead = conn.execute("SELECT COUNT(*) c FROM tasks WHERE status IN "
                                 "('QUEUED','MAKING')").fetchone()["c"]
            return {"ok": True, "order_id": oid, "pickup_no": pickup,
                    "amount": amount, "discount": discount,
                    "eta_minutes": round(eta_seconds(conn, ahead) / 60)}
    finally:
        conn.close()


def pay_order(oid):
    conn = db.connect()
    try:
        with LOCK:
            o = conn.execute("SELECT * FROM orders WHERE order_id=?", (oid,)).fetchone()
            if o is None:
                bad("订单不存在", 404)
            if o["status"] != "PENDING":
                bad("订单状态为 %s，不能支付" % STATUS_CN.get(o["status"], o["status"]))
            conn.execute("UPDATE orders SET status='MAKING', paid_at=? "
                         "WHERE order_id=?", (db.now(), oid))
            seq = conn.execute("SELECT COALESCE(MAX(seq_no),0)+1 n FROM tasks"
                               ).fetchone()["n"]
            conn.execute(
                "INSERT INTO tasks(order_id,seq_no,priority,status,created_at)"
                " VALUES(?,?,?,?,?)", (oid, seq, 0, "QUEUED", db.now()))
            # 先提交订单与工单，避免后续跨连接写入时持锁冲突
            conn.commit()
            # 下单用券 → 核销；有会员 → 累计消费与积分；发支付成功通知
            try:
                from core import coupons, notify
                row = conn.execute("SELECT code FROM order_coupons WHERE order_id=?",
                                   (oid,)).fetchone()
                if row:
                    # 用券门槛按下单前的原始金额校验（amount 已是折后价）
                    original = float(o["amount"]) + float(o["discount"] or 0)
                    coupons.redeem(row["code"], order_id=oid,
                                   member_id=o["member_id"], amount=original)
                if o["member_id"]:
                    from core import members
                    members.add_spend(o["member_id"], o["amount"], "订单 %s" % oid)
                notify.init_schema()
                notify.notify_order_paid(o["pickup_no"], o["amount"], 5)
            except Exception as exc:
                sys.stderr.write("pay side-effects failed: %r\n" % (exc,))
            conn.commit()
            ahead = conn.execute(
                "SELECT COUNT(*) c FROM tasks WHERE status IN ('QUEUED','MAKING') "
                "AND task_id < (SELECT MAX(task_id) FROM tasks)").fetchone()["c"]
            return {"ok": True, "order_id": oid, "pickup_no": o["pickup_no"],
                    "seq_no": seq, "ahead_cups": ahead,
                    "eta_minutes": round(eta_seconds(conn, ahead) / 60)}
    finally:
        conn.close()


def get_order(oid):
    conn = db.connect()
    try:
        o = conn.execute("SELECT * FROM orders WHERE order_id=?", (oid,)).fetchone()
        if o is None:
            bad("订单不存在", 404)
        items = conn.execute(
            "SELECT i.sku,p.name,i.qty,i.sugar,i.ice,i.toppings FROM order_items i "
            "JOIN products p ON p.sku=i.sku WHERE i.order_id=?", (oid,)).fetchall()
        tasks = conn.execute(
            "SELECT task_id,seq_no,status FROM tasks WHERE order_id=? ORDER BY seq_no",
            (oid,)).fetchall()
        ahead = 0
        if o["status"] == "MAKING":
            ahead = conn.execute(
                "SELECT COUNT(*) c FROM tasks WHERE status IN ('QUEUED','MAKING') "
                "AND seq_no < (SELECT MIN(seq_no) FROM tasks WHERE order_id=?)",
                (oid,)).fetchone()["c"]
        return {"ok": True, "order": {
            "order_id": o["order_id"], "pickup_no": o["pickup_no"],
            "status": o["status"], "status_cn": STATUS_CN.get(o["status"], o["status"]),
            "amount": o["amount"], "created_at": o["created_at"],
            "items": [rowdict(i) for i in items],
            "tasks": [rowdict(t) for t in tasks],
            "ahead_cups": ahead,
            "eta_minutes": round(eta_seconds(conn, ahead) / 60) if ahead else 0,
        }}
    finally:
        conn.close()


def cancel_order(oid):
    conn = db.connect()
    try:
        with LOCK:
            o = conn.execute("SELECT * FROM orders WHERE order_id=?", (oid,)).fetchone()
            if o is None:
                bad("订单不存在", 404)
            if o["status"] not in ("PENDING",):
                bad("只有待支付订单可以取消")
            conn.execute("UPDATE orders SET status='CANCELLED' WHERE order_id=?", (oid,))
            conn.commit()
            return {"ok": True}
    finally:
        conn.close()


def kds_list():
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT t.task_id,t.seq_no,t.status,t.priority,t.created_at,"
            "t.started_at,t.finished_at,o.pickup_no,o.order_id "
            "FROM tasks t JOIN orders o ON o.order_id=t.order_id "
            "WHERE t.status IN ('QUEUED','MAKING','DONE') "
            "ORDER BY t.priority DESC, t.seq_no ASC").fetchall()
        out = []
        for r in rows:
            items = conn.execute(
                "SELECT p.name,i.qty,i.sugar,i.ice,i.toppings FROM order_items i "
                "JOIN products p ON p.sku=i.sku WHERE i.order_id=?",
                (r["order_id"],)).fetchall()
            out.append({**rowdict(r), "items": [rowdict(i) for i in items]})
        return {"ok": True, "tasks": out}
    finally:
        conn.close()


def task_action(tid, action):
    conn = db.connect()
    try:
        with LOCK:
            t = conn.execute("SELECT * FROM tasks WHERE task_id=?", (tid,)).fetchone()
            if t is None:
                bad("工单不存在", 404)
            if action == "start":
                if t["status"] != "QUEUED":
                    bad("工单当前状态不可开始")
                conn.execute("UPDATE tasks SET status='MAKING', started_at=? "
                             "WHERE task_id=?", (db.now(), tid))
            elif action == "finish":
                if t["status"] not in ("QUEUED", "MAKING"):
                    bad("工单当前状态不可完成")
                conn.execute("UPDATE tasks SET status='DONE', finished_at=? "
                             "WHERE task_id=?", (db.now(), tid))
                deduct_materials(conn, t["order_id"])
                mark_ready_if_done(conn, t["order_id"])
            elif action == "priority":
                conn.execute("UPDATE tasks SET priority=1 WHERE task_id=?", (tid,))
            else:
                bad("未知操作")
            conn.commit()
            return {"ok": True, "task": rowdict(
                conn.execute("SELECT * FROM tasks WHERE task_id=?", (tid,)).fetchone())}
    finally:
        conn.close()


def deduct_materials(conn, order_id):
    items = conn.execute("SELECT sku,qty FROM order_items WHERE order_id=?",
                         (order_id,)).fetchall()
    for it in items:
        for r in conn.execute("SELECT material_id,qty FROM recipe WHERE sku=?",
                              (it["sku"],)).fetchall():
            conn.execute("UPDATE materials SET stock_qty = MAX(0, stock_qty - ?) "
                         "WHERE material_id=?",
                         (r["qty"] * it["qty"], r["material_id"]))


def mark_ready_if_done(conn, order_id):
    left = conn.execute("SELECT COUNT(*) c FROM tasks WHERE order_id=? AND "
                        "status!='DONE'", (order_id,)).fetchone()["c"]
    if left == 0:
        conn.execute("UPDATE orders SET status='READY' WHERE order_id=?", (order_id,))


def notify_devices(pickup_no, order_id):
    """把叫号指令写进设备发件箱，由设备网关异步下发给叫号屏与打印机。"""
    try:
        from devices import gateway
        gateway.init_schema()
        gateway.enqueue("screen", '{"cmd":"CALL","pickup_no":"%s"}' % pickup_no)
        conn = db.connect()
        try:
            items = conn.execute(
                "SELECT p.name,i.qty FROM order_items i JOIN products p "
                "ON p.sku=i.sku WHERE i.order_id=?", (order_id,)).fetchall()
        finally:
            conn.close()
        text = "%s  " % pickup_no + "、".join(
            "%s×%d" % (i["name"], i["qty"]) for i in items)
        gateway.enqueue("printer",
                        json.dumps({"cmd": "PRINT", "text": text},
                                   ensure_ascii=False))
        gateway.enqueue("machine",
                        json.dumps({"cmd": "TASK",
                                    "task": {"order_id": order_id,
                                             "pickup_no": pickup_no}},
                                   ensure_ascii=False))
    except Exception as exc:      # 设备异常不影响主流程
        sys.stderr.write("notify_devices failed: %r\n" % (exc,))


def device_state():
    try:
        from devices import gateway
        return {"ok": True, "devices": gateway.devices_snapshot(),
                "pending_commands": gateway.pending_count()}
    except Exception as exc:
        return {"ok": False, "error": "设备网关不可用: %s" % exc}

def call_next():
    conn = db.connect()
    try:
        with LOCK:
            t = conn.execute(
                "SELECT t.task_id,t.order_id,o.pickup_no FROM tasks t "
                "JOIN orders o ON o.order_id=t.order_id "
                "WHERE t.status='DONE' AND o.status='READY' "
                "ORDER BY t.seq_no ASC LIMIT 1").fetchone()
            if t is None:
                bad("没有等待叫号的订单", 409)
            conn.execute("INSERT INTO calls(task_id,pickup_no,called_at) "
                         "VALUES(?,?,?)", (t["task_id"], t["pickup_no"], db.now()))
            conn.commit()
            notify_devices(t["pickup_no"], t["order_id"])
            return {"ok": True, "pickup_no": t["pickup_no"]}
    finally:
        conn.close()


def screen_state():
    conn = db.connect()
    try:
        last = conn.execute("SELECT pickup_no,called_at FROM calls ORDER BY "
                            "call_id DESC LIMIT 1").fetchone()
        ready = conn.execute(
            "SELECT o.pickup_no FROM orders o WHERE o.status='READY' "
            "ORDER BY o.order_id ASC LIMIT 8").fetchall()
        return {"ok": True,
                "calling": last["pickup_no"] if last else None,
                "called_at": last["called_at"] if last else None,
                "ready": [r["pickup_no"] for r in ready]}
    finally:
        conn.close()


def pickup(pickup_no):
    conn = db.connect()
    try:
        with LOCK:
            o = conn.execute("SELECT * FROM orders WHERE pickup_no=? AND "
                             "status='READY'", (pickup_no,)).fetchone()
            if o is None:
                bad("取餐号无效或尚未制作完成", 404)
            conn.execute("UPDATE orders SET status='DONE', done_at=? WHERE order_id=?",
                         (db.now(), o["order_id"]))
            conn.commit()
            return {"ok": True, "order_id": o["order_id"], "pickup_no": pickup_no}
    finally:
        conn.close()


def admin_summary():
    conn = db.connect()
    today = db.now()[:10]
    try:
        revenue = conn.execute(
            "SELECT COALESCE(SUM(amount),0) s FROM orders WHERE status IN "
            "('MAKING','READY','DONE') AND substr(created_at,1,10)=?",
            (today,)).fetchone()["s"]
        cups = conn.execute(
            "SELECT COALESCE(SUM(i.qty),0) s FROM order_items i JOIN orders o "
            "ON o.order_id=i.order_id WHERE o.status IN ('MAKING','READY','DONE') "
            "AND substr(o.created_at,1,10)=?", (today,)).fetchone()["s"]
        orders = conn.execute(
            "SELECT COUNT(*) c FROM orders WHERE substr(created_at,1,10)=?",
            (today,)).fetchone()["c"]
        done = conn.execute(
            "SELECT COUNT(*) c FROM orders WHERE status='DONE' AND "
            "substr(created_at,1,10)=?", (today,)).fetchone()["c"]
        low = conn.execute(
            "SELECT material_id,name,stock_qty,safety_qty FROM materials "
            "WHERE stock_qty < safety_qty ORDER BY stock_qty").fetchall()
        avg_wait = conn.execute(
            "SELECT AVG((julianday(done_at)-julianday(created_at))*24*60) a "
            "FROM orders WHERE status='DONE' AND done_at IS NOT NULL").fetchone()["a"]
        return {"ok": True, "date": today,
                "revenue": round(revenue, 2), "cups": cups, "orders": orders,
                "done": done,
                "avg_wait_minutes": round(avg_wait, 1) if avg_wait is not None else None,
                "low_stock": [rowdict(r) for r in low]}
    finally:
        conn.close()


def materials_list():
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM materials ORDER BY material_id").fetchall()
        return {"ok": True, "materials": [rowdict(r) for r in rows]}
    finally:
        conn.close()


def restock(payload):
    mid = payload.get("material_id")
    qty = float(payload.get("qty", 0))
    if not mid or qty <= 0:
        bad("参数不完整")
    conn = db.connect()
    try:
        with LOCK:
            conn.execute("UPDATE materials SET stock_qty = stock_qty + ? "
                         "WHERE material_id=?", (qty, mid))
            conn.commit()
            return {"ok": True}
    finally:
        conn.close()


# --------------------------------------------------------------------- HTTP
def member_register(body):
    from core import members
    m = members.register(body.get("phone", ""), body.get("nickname", ""))
    return {"ok": True, "member": m}


def member_detail(phone):
    from core import members
    m = members.get_by_phone(phone)
    if m is None:
        bad("会员不存在", 404)
    return {"ok": True, "member": m}


def member_coupons(phone):
    from core import coupons, members
    m = members.get_by_phone(phone)
    if m is None:
        bad("会员不存在", 404)
    return {"ok": True, "coupons": coupons.list_for_member(m["member_id"])}


def coupon_issue(body):
    from core import coupons
    coupons.seed_templates()
    c = coupons.issue(body.get("template_id"), body.get("member_id"))
    return {"ok": True, "coupon": c}


def coupon_check(body):
    from core import coupons
    ok, reason, discount = coupons.validate(
        body.get("code", ""), body.get("member_id"),
        float(body.get("amount", 0)))
    if not ok:
        bad(reason)
    return {"ok": True, "discount": discount}


def auth_login(body):
    from core import rbac
    rbac.seed_users()
    return {"ok": True, **rbac.login(body.get("username", ""),
                                     body.get("password", ""))}


def report_today():
    import time as _time
    from reports import etl
    return {"ok": True, "report": etl.build_daily(_time.strftime("%Y-%m-%d"))}


def audit_recent():
    from core import audit
    return {"ok": True, "items": audit.query(limit=50)}


def edge_state():
    from edge import sync
    sync.init_schema()
    return {"ok": True, "queue_depth": sync.queue_depth(),
            "conflicts": sync.conflicts()}


def edge_resolve(body, cid):
    from edge import sync
    resolution = (body.get("resolution") or "").upper()
    sync.resolve_conflict(int(cid), resolution)
    return {"ok": True}


def pay_create(body):
    from core import payments
    p = payments.create(int(body.get("order_id", 0)),
                        float(body.get("amount", 0)),
                        body.get("channel", "WECHAT"))
    return {"ok": True, "payment": p}


def pay_summary(date=None):
    import time as _time
    from core import payments
    d = date or _time.strftime("%Y-%m-%d")
    return {"ok": True, "date": d, "summary": payments.daily_summary(d)}


def pay_reconcile(body):
    from core import payments
    return {"ok": True, "result": payments.reconcile(
        body.get("channel", "WECHAT"), body.get("bill_date", ""))}


def stores_list():
    from core import stores
    return {"ok": True, "stores": stores.list_stores()}


def store_stock(store_id):
    from core import stores
    st = stores.get_store(store_id)
    if st is None:
        bad("门店不存在", 404)
    return {"ok": True, "store": st, "stock": stores.stock_of(store_id)}


def transfer_create(body):
    from core import stores
    try:
        t = stores.create_transfer(body.get("from_store", ""),
                                   body.get("to_store", ""),
                                   body.get("material_id", ""),
                                   float(body.get("qty", 0)),
                                   body.get("note", ""),
                                   body.get("operator", ""))
    except stores.StoreError as exc:
        bad(str(exc))
    return {"ok": True, "transfer": t}


def transfer_approve(body, tid):
    from core import stores
    try:
        t = stores.approve_transfer(int(tid), body.get("operator", ""))
    except stores.StoreError as exc:
        bad(str(exc))
    return {"ok": True, "transfer": t}


def slots_list(store_id, day):
    from core import reservations
    reservations.make_slots(store_id, day)
    return {"ok": True, "slots": reservations.availability(store_id, day)}


def reserve_create(body):
    from core import reservations
    r = reservations.book(int(body.get("member_id", 0)),
                          body.get("store_id", ""),
                          int(body.get("slot_id", 0)), body.get("note", ""))
    return {"ok": True, "reservation": r}


def reserve_cancel(body, rid):
    from core import reservations
    return {"ok": True, "reservation": reservations.cancel(int(rid))}


def reserve_member(member_id):
    from core import reservations
    return {"ok": True, "reservations": reservations.list_member(int(member_id))}


def transfers_list():
    from core import stores
    return {"ok": True, "transfers": stores.list_transfers()}


def transfer_reject(body, tid):
    from core import stores
    return {"ok": True, "transfer": stores.reject_transfer(
        int(tid), body.get("operator", ""))}


def notifications_list():
    from core import notify
    notify.init_schema()
    return {"ok": True, "queue": notify.list_queue(limit=30),
            "stats": notify.stats()}


def notifications_dispatch():
    from core import notify
    notify.init_schema()
    return {"ok": True, "result": notify.dispatch()}


def analytics_overview():
    from core import analytics
    return {"ok": True, **analytics.overview()}


def report_products():
    import time as _time
    from reports import etl
    day = _time.strftime("%Y-%m-%d")
    return {"ok": True, "products": etl.build_product(day)}


def health_deep():
    from core import health
    return {"ok": True, "result": health.deep_check()}


def _version():
    try:
        from core import version
        return version.VERSION
    except Exception:
        return "unknown"


def metrics_state():
    from core import metrics
    return {"ok": True, "metrics": metrics.metrics.snapshot()}


def feedback_create(body):
    from core import feedback
    f = feedback.create(int(body.get("rating", 0)),
                        order_id=body.get("order_id"),
                        store_id=body.get("store_id"),
                        sku=body.get("sku"),
                        member_id=body.get("member_id"),
                        tags=body.get("tags") or [],
                        comment=body.get("comment", ""))
    return {"ok": True, "feedback": f}


def feedback_summary(store_id=None):
    from core import feedback
    return {"ok": True, "summary": feedback.summary(store_id=store_id),
            "recent": feedback.recent(limit=10, store_id=store_id)}


ROUTES = [
    (r"^GET /api/health$", lambda *a: {"ok": True, "service": "chaxu",
                                       "version": _version()}),
    (r"^GET /api/store$", lambda *a: store_info()),
    (r"^GET /api/menu$", lambda *a: menu()),
    (r"^POST /api/orders$", lambda body, *a: create_order(body)),
    (r"^GET /api/orders/(\d+)$", lambda body, oid: get_order(int(oid))),
    (r"^POST /api/orders/(\d+)/pay$", lambda body, oid: pay_order(int(oid))),
    (r"^POST /api/orders/(\d+)/cancel$", lambda body, oid: cancel_order(int(oid))),
    (r"^GET /api/kds$", lambda *a: kds_list()),
    (r"^POST /api/kds/(\d+)/start$", lambda body, t: task_action(int(t), "start")),
    (r"^POST /api/kds/(\d+)/finish$", lambda body, t: task_action(int(t), "finish")),
    (r"^POST /api/kds/(\d+)/priority$", lambda body, t: task_action(int(t), "priority")),
    (r"^POST /api/call$", lambda *a: call_next()),
    (r"^GET /api/screen$", lambda *a: screen_state()),
    (r"^GET /api/devices$", lambda *a: device_state()),
    (r"^POST /api/pickup$", lambda body: pickup(body.get("pickup_no", ""))),
    (r"^GET /api/admin/summary$", lambda *a: admin_summary()),
    (r"^POST /api/members$", lambda body: member_register(body)),
    (r"^GET /api/members/(\d{11})$", lambda body, phone: member_detail(phone)),
    (r"^GET /api/members/(\d{11})/coupons$",
     lambda body, phone: member_coupons(phone)),
    (r"^POST /api/coupons/issue$", lambda body: coupon_issue(body)),
    (r"^POST /api/coupons/validate$", lambda body: coupon_check(body)),
    (r"^POST /api/auth/login$", lambda body: auth_login(body)),
    (r"^GET /api/reports/daily$", lambda *a: report_today()),
    (r"^GET /api/audit$", lambda *a: audit_recent()),
    (r"^GET /api/edge$", lambda *a: edge_state()),
    (r"^POST /api/edge/conflicts/(\d+)/resolve$",
     lambda body, cid: edge_resolve(body, cid)),
    (r"^POST /api/payments$", lambda body: pay_create(body)),
    (r"^GET /api/payments/summary$", lambda *a: pay_summary()),
    (r"^POST /api/payments/reconcile$", lambda body: pay_reconcile(body)),
    (r"^GET /api/stores$", lambda *a: stores_list()),
    (r"^GET /api/stores/(\w+)/stock$", lambda body, sid: store_stock(sid)),
    (r"^POST /api/transfers$", lambda body: transfer_create(body)),
    (r"^POST /api/transfers/(\d+)/approve$",
     lambda body, tid: transfer_approve(body, tid)),
    (r"^GET /api/reservations/slots/(\w+)/(\d{4}-\d{2}-\d{2})$",
     lambda body, sid, day: slots_list(sid, day)),
    (r"^POST /api/reservations$", lambda body: reserve_create(body)),
    (r"^POST /api/reservations/(\d+)/cancel$", lambda body, rid: reserve_cancel(body, rid)),
    (r"^GET /api/reservations/member/(\d+)$",
     lambda body, mid: reserve_member(mid)),
    (r"^GET /api/transfers$", lambda *a: transfers_list()),
    (r"^POST /api/transfers/(\d+)/reject$",
     lambda body, tid: transfer_reject(body, tid)),
    (r"^GET /api/notifications$", lambda *a: notifications_list()),
    (r"^POST /api/notifications/dispatch$", lambda *a: notifications_dispatch()),
    (r"^GET /api/metrics$", lambda *a: metrics_state()),
    (r"^GET /api/health/deep$", lambda *a: health_deep()),
    (r"^GET /api/analytics/overview$", lambda *a: analytics_overview()),
    (r"^GET /api/reports/products$", lambda *a: report_products()),
    (r"^POST /api/feedback$", lambda body: feedback_create(body)),
    (r"^GET /api/feedback$", lambda *a: feedback_summary()),
    (r"^GET /api/feedback/(\w+)$", lambda body, sid: feedback_summary(sid)),
    (r"^GET /api/admin/materials$", lambda *a: materials_list()),
    (r"^POST /api/admin/restock$", lambda body: restock(body)),
]

MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png",
        ".svg": "image/svg+xml", ".ico": "image/x-icon"}


class Handler(BaseHTTPRequestHandler):
    server_version = "ChaXu/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    # ---------- 输出
    def send_json(self, payload, code=200):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
        self._record(code)

    def _record(self, code):
        """记录耗时与状态码，供 /api/metrics 使用。"""
        try:
            from core import metrics
            started = getattr(self, "_started_at", None)
            if started is None:
                return
            metrics.metrics.record(getattr(self, "_path", ""), code,
                                   (time.time() - started) * 1000)
        except Exception:
            pass

    def send_file(self, path):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            self.send_error(404, "Not Found")
            return
        ext = os.path.splitext(path)[1].lower()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            return json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            bad("请求体不是合法 JSON")

    # ---------- 路由
    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method):
        import time as _time
        path = urlparse(self.path).path
        self._started_at = _time.time()
        self._path = path
        if path.startswith("/api/"):
            # 简易限流：按来源 IP 区分读写（压测可用 CHAXU_RATE_DISABLED=1 关闭）
            try:
                from core import ratelimit
                if os.environ.get("CHAXU_RATE_DISABLED") != "1":
                    kind = "write" if method == "POST" else "read"
                    ok, retry = ratelimit.check(kind, self.client_address[0])
                    if not ok:
                        self.send_json({"ok": False, "error": "请求过于频繁，请稍后重试",
                                        "retry_after": retry}, 429)
                        return
            except Exception:
                pass
            try:
                body = self.read_body() if method == "POST" else {}
            except ApiError as exc:
                self.send_json({"ok": False, "error": exc.msg}, exc.code)
                return
            for pattern, fn in ROUTES:
                m = re.match(pattern, "%s %s" % (method, path))
                if m:
                    try:
                        with LOCK:
                            result = fn(body, *m.groups())
                        self.send_json(result)
                    except ApiError as e:
                        self.send_json({"ok": False, "error": e.msg}, e.code)
                    except Exception:
                        traceback.print_exc()
                        self.send_json({"ok": False, "error": "服务器内部错误"}, 500)
                    return
            self.send_json({"ok": False, "error": "接口不存在"}, 404)
            return
        # 静态文件
        if path == "/":
            path = "/index.html"
        safe = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not safe.startswith(STATIC):
            self.send_error(403, "Forbidden")
            return
        self.send_file(safe)


def main():
    port = 8000
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    db.init_db()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("茶序 demo 已启动：http://127.0.0.1:%d/" % port)
    print("  顾客点单 /  后厨 /kds.html  叫号屏 /screen.html  店长看板 /admin.html")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
