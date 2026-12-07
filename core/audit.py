"""审计日志：记录谁、什么时候、对什么对象做了什么，前后值是什么。

用途
    1. 店长看"谁把库存改了"；
    2. 纠纷时还原操作链；
    3. 质量报告里统计"高风险操作"频次。
"""
from __future__ import annotations

import json
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    actor      TEXT NOT NULL,            -- 用户名或设备号
    role       TEXT NOT NULL DEFAULT '',
    action     TEXT NOT NULL,            -- order.pay / kds.finish / material.restock
    entity     TEXT NOT NULL,            -- order/task/material/coupon/member
    entity_id  TEXT NOT NULL DEFAULT '',
    before     TEXT NOT NULL DEFAULT '',
    after      TEXT NOT NULL DEFAULT '',
    ip         TEXT NOT NULL DEFAULT '',
    result     TEXT NOT NULL DEFAULT 'OK',  -- OK / FAIL
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(created_at);
"""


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
        conn.commit()
    finally:
        if own:
            conn.close()


def _dump(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value[:2000]
    try:
        return json.dumps(value, ensure_ascii=False)[:2000]
    except (TypeError, ValueError):
        return str(value)[:2000]


def log(action, entity, entity_id="", actor="system", role="", before=None,
        after=None, ip="", result="OK", conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        cur = conn.execute(
            "INSERT INTO audit_log(actor,role,action,entity,entity_id,before,"
            "after,ip,result,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (actor, role, action, entity, str(entity_id), _dump(before),
             _dump(after), ip, result, now()))
        conn.commit()
        return cur.lastrowid
    finally:
        if own:
            conn.close()


def query(entity=None, entity_id=None, actor=None, action=None, limit=100,
          offset=0, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        sql = "SELECT * FROM audit_log WHERE 1=1"
        args = []
        if entity:
            sql += " AND entity=?"
            args.append(entity)
        if entity_id:
            sql += " AND entity_id=?"
            args.append(str(entity_id))
        if actor:
            sql += " AND actor=?"
            args.append(actor)
        if action:
            sql += " AND action LIKE ?"
            args.append(action + "%")
        sql += " ORDER BY audit_id DESC LIMIT ? OFFSET ?"
        args += [limit, offset]
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        if own:
            conn.close()


def stats(days=7, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        since = time.strftime("%Y-%m-%d %H:%M:%S",
                              time.localtime(time.time() - days * 86400))
        rows = conn.execute(
            "SELECT action,COUNT(*) c FROM audit_log WHERE created_at>=? "
            "GROUP BY action ORDER BY c DESC", (since,)).fetchall()
        failed = conn.execute(
            "SELECT COUNT(*) c FROM audit_log WHERE result='FAIL' AND created_at>=?",
            (since,)).fetchone()["c"]
        return {"by_action": {r["action"]: r["c"] for r in rows},
                "failed": failed, "days": days}
    finally:
        if own:
            conn.close()


def high_risk(limit=20, conn=None):
    """高危操作：改库存、改价格、退款、删券。"""
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT * FROM audit_log WHERE action IN "
            "('material.restock','product.update','order.refund','coupon.revoke') "
            "ORDER BY audit_id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()
