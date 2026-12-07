"""通知服务：模板渲染、发送队列、重试、统计。

演示环境不真正发短信，而是把消息写入队列并"发送"到本地日志（可换成短信/订阅消息网关）。
通道：SMS（短信）、WX（小程序订阅消息）、SCREEN（店内屏播报）。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time

TEMPLATES = [
    ("ORDER_PAID", "支付成功通知", "SMS", "支付成功",
     "您好，订单 {pickup_no} 已支付 {amount} 元，正在制作，预计 {eta} 分钟。"),
    ("ORDER_READY", "取餐提醒", "WX", "您的奶茶好了",
     "取餐号 {pickup_no} 已做好，请到柜台取餐。"),
    ("CALL", "叫号播报", "SCREEN", "叫号",
     "请 {pickup_no} 号顾客取餐。"),
    ("RESERVATION_OK", "预约成功", "SMS", "预约成功",
     "您已预约 {date} {slot} 到店自提，门店 {store}。"),
    ("LOW_STOCK", "库存预警", "WX", "原料不足",
     "原料 {material} 低于安全库存，剩余 {qty}，建议补货。"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS notify_templates (
    code    TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    channel TEXT NOT NULL,
    title   TEXT NOT NULL,
    body    TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS notify_queue (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    channel    TEXT NOT NULL,
    target     TEXT NOT NULL,
    code       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'PENDING',
    retries    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    sent_at    TEXT,
    error      TEXT
);
CREATE TABLE IF NOT EXISTS notify_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_id   INTEGER,
    channel    TEXT,
    target     TEXT,
    body       TEXT,
    result     TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_queue_status ON notify_queue(status, id);
"""

PLACEHOLDER = re.compile(r"\{(\w+)\}")


def db_path():
    return os.environ.get("CHAXU_DB", os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chaxu.db"))


def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def init_schema(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        conn.executescript(SCHEMA)
        conn.execute("SELECT COUNT(*) FROM notify_templates")  # 触发建表校验
        for code, name, channel, title, body in TEMPLATES:
            conn.execute(
                "INSERT OR IGNORE INTO notify_templates(code,name,channel,title,body)"
                " VALUES(?,?,?,?,?)", (code, name, channel, title, body))
        conn.commit()
    finally:
        if own:
            conn.close()


class NotifyError(Exception):
    pass


def render(text, payload):
    """把 {key} 替换成 payload 里的值；缺失字段原样保留，便于发现漏配。"""
    def sub(m):
        key = m.group(1)
        return str(payload.get(key, m.group(0)))
    return PLACEHOLDER.sub(sub, text)


def template(code, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        row = conn.execute("SELECT * FROM notify_templates WHERE code=? AND enabled=1",
                           (code,)).fetchone()
        if row is None:
            raise NotifyError("通知模板不存在: %s" % code)
        return dict(row)
    finally:
        if own:
            conn.close()


def enqueue(code, target, payload=None, channel=None, conn=None):
    """渲染模板并放入发送队列。"""
    own = conn is None
    conn = conn or connect()
    try:
        tpl = template(code, conn)
        title = render(tpl["title"], payload or {})
        body = render(tpl["body"], payload or {})
        cur = conn.execute(
            "INSERT INTO notify_queue(channel,target,code,title,body,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (channel or tpl["channel"], str(target), code, title, body, now()))
        conn.commit()
        return {"id": cur.lastrowid, "channel": channel or tpl["channel"],
                "target": str(target), "title": title, "body": body}
    finally:
        if own:
            conn.close()


def pending(limit=100, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT * FROM notify_queue WHERE status='PENDING' "
                            "ORDER BY id LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def dispatch(handler=None, limit=100, conn=None):
    """发送队列中的消息。handler(channel,target,title,body) 返回 True/抛异常。"""
    own = conn is None
    conn = conn or connect()
    stats = {"sent": 0, "failed": 0}
    try:
        for m in pending(limit, conn):
            try:
                if handler:
                    ok = handler(m["channel"], m["target"], m["title"], m["body"])
                else:
                    ok = True          # 演示：直接视为成功
                if not ok:
                    raise RuntimeError("网关返回失败")
                conn.execute("UPDATE notify_queue SET status='SENT', sent_at=? "
                             "WHERE id=?", (now(), m["id"]))
                conn.execute("INSERT INTO notify_log(queue_id,channel,target,body,"
                             "result,created_at) VALUES(?,?,?,?,?,?)",
                             (m["id"], m["channel"], m["target"], m["body"],
                              "OK", now()))
                stats["sent"] += 1
            except Exception as exc:
                retries = m["retries"] + 1
                status = "FAILED" if retries >= 5 else "PENDING"
                conn.execute("UPDATE notify_queue SET retries=?, status=?, error=? "
                             "WHERE id=?", (retries, status, str(exc)[:200], m["id"]))
                stats["failed"] += 1
        conn.commit()
        return stats
    finally:
        if own:
            conn.close()


def list_queue(status=None, limit=50, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        sql = "SELECT * FROM notify_queue"
        args = []
        if status:
            sql += " WHERE status=?"
            args.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        if own:
            conn.close()


def stats(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT status,COUNT(*) c FROM notify_queue "
                            "GROUP BY status").fetchall()
        return {r["status"]: r["c"] for r in rows}
    finally:
        if own:
            conn.close()


def notify_order_paid(pickup_no, amount, eta, phone=None):
    payload = {"pickup_no": pickup_no, "amount": amount, "eta": eta}
    return enqueue("ORDER_PAID", phone or "miniapp", payload,
                   channel="SMS" if phone else "WX")


def notify_ready(pickup_no, phone=None):
    return enqueue("ORDER_READY", phone or "miniapp", {"pickup_no": pickup_no})


def notify_call(pickup_no):
    return enqueue("CALL", "store-screen", {"pickup_no": pickup_no},
                   channel="SCREEN")
