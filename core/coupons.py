"""优惠券域：券模板、发放、校验、核销、过期扫描。

券类型：
    AMOUNT  满减券（满 min_amount 减 value 元）
    DISCOUNT 折扣券（value 为 0~0.95 的折扣率，如 0.9 = 9 折）
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import string
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS coupon_templates (
    template_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL,            -- AMOUNT / DISCOUNT
    value       REAL NOT NULL,
    min_amount  REAL NOT NULL DEFAULT 0,
    valid_days  INTEGER NOT NULL DEFAULT 7,
    enabled     INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS coupons (
    coupon_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    template_id TEXT NOT NULL,
    member_id   INTEGER,
    status      TEXT NOT NULL DEFAULT 'UNUSED',   -- UNUSED/USED/EXPIRED
    issued_at   TEXT NOT NULL,
    expire_at   TEXT NOT NULL,
    used_at     TEXT,
    order_id    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_coupons_member ON coupons(member_id, status);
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


def stamp(days=0):
    return time.strftime("%Y-%m-%d %H:%M:%S",
                         time.localtime(time.time() + days * 86400))


def init_schema(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        if own:
            conn.close()


def seed_templates(conn=None):
    """演示用券模板。"""
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        if conn.execute("SELECT COUNT(*) c FROM coupon_templates").fetchone()["c"]:
            return
        rows = [
            ("CP-NEW5", "新人 5 元券", "AMOUNT", 5.0, 15.0, 30, 1),
            ("CP-FULL20", "满 20 减 3", "AMOUNT", 3.0, 20.0, 7, 1),
            ("CP-90", "9 折券", "DISCOUNT", 0.9, 0.0, 7, 1),
            ("CP-BDAY", "生日 8 折", "DISCOUNT", 0.8, 0.0, 30, 1),
        ]
        conn.executemany(
            "INSERT INTO coupon_templates(template_id,name,kind,value,min_amount,"
            "valid_days,enabled,created_at) VALUES(?,?,?,?,?,?,?,?)",
            [(a, b, c, d, e, f, g, now()) for (a, b, c, d, e, f, g) in rows])
        conn.commit()
    finally:
        if own:
            conn.close()


class CouponError(Exception):
    pass


def _gen_code():
    alphabet = string.ascii_uppercase + string.digits
    return "CX" + "".join(random.choice(alphabet) for _ in range(10))


def issue(template_id, member_id=None, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        tpl = conn.execute("SELECT * FROM coupon_templates WHERE template_id=? "
                           "AND enabled=1", (template_id,)).fetchone()
        if tpl is None:
            raise CouponError("券模板不存在或已停用")
        if member_id is not None:
            exists = conn.execute("SELECT 1 FROM members WHERE member_id=?",
                                  (member_id,)).fetchone()
            if not exists:
                raise CouponError("会员不存在")
        code = _gen_code()
        while conn.execute("SELECT 1 FROM coupons WHERE code=?", (code,)).fetchone():
            code = _gen_code()
        expire_at = stamp(tpl["valid_days"])
        cur = conn.execute(
            "INSERT INTO coupons(code,template_id,member_id,issued_at,expire_at)"
            " VALUES(?,?,?,?,?)", (code, template_id, member_id, now(), expire_at))
        conn.commit()
        return get(cur.lastrowid, conn)
    finally:
        if own:
            conn.close()


def get(coupon_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute(
            "SELECT c.*, t.name, t.kind, t.value, t.min_amount FROM coupons c "
            "JOIN coupon_templates t ON t.template_id=c.template_id "
            "WHERE c.coupon_id=?", (coupon_id,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def get_by_code(code, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute(
            "SELECT c.*, t.name, t.kind, t.value, t.min_amount FROM coupons c "
            "JOIN coupon_templates t ON t.template_id=c.template_id "
            "WHERE c.code=?", (code,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def discount_for(coupon, amount):
    """计算该券对金额的减免额；不满足门槛返回 0。"""
    if coupon is None:
        return 0.0
    if amount < coupon["min_amount"]:
        return 0.0
    if coupon["kind"] == "AMOUNT":
        return round(min(coupon["value"], amount), 2)
    if coupon["kind"] == "DISCOUNT":
        rate = float(coupon["value"])
        rate = min(max(rate, 0.1), 0.99)
        return round(amount * (1 - rate), 2)
    return 0.0


def validate(code, member_id=None, amount=0.0, conn=None):
    """校验券可用性，返回 (ok, reason, discount)。"""
    own = conn is None
    conn = conn or connect()
    try:
        c = get_by_code(code, conn)
        if c is None:
            return False, "券码不存在", 0.0
        if c["status"] == "USED":
            return False, "该券已使用", 0.0
        if c["status"] == "EXPIRED" or c["expire_at"] < now():
            return False, "该券已过期", 0.0
        if c["member_id"] and member_id and int(c["member_id"]) != int(member_id):
            return False, "该券不属于当前会员", 0.0
        if amount < c["min_amount"]:
            return False, "未满足最低消费 %s 元" % c["min_amount"], 0.0
        d = discount_for(c, amount)
        if d <= 0:
            return False, "该券不可用于本单", 0.0
        return True, "ok", d
    finally:
        if own:
            conn.close()


def redeem(code, order_id=None, member_id=None, amount=0.0, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        ok, reason, discount = validate(code, member_id, amount, conn)
        if not ok:
            raise CouponError(reason)
        conn.execute("UPDATE coupons SET status='USED', used_at=?, order_id=? "
                     "WHERE code=?", (now(), order_id, code))
        conn.commit()
        return {"code": code, "discount": discount, "order_id": order_id}
    finally:
        if own:
            conn.close()


def expire_scan(conn=None):
    """把过期未用的券置为 EXPIRED，返回受影响条数。"""
    own = conn is None
    conn = conn or connect()
    try:
        cur = conn.execute(
            "UPDATE coupons SET status='EXPIRED' WHERE status='UNUSED' "
            "AND expire_at < ?", (now(),))
        conn.commit()
        return cur.rowcount
    finally:
        if own:
            conn.close()


def list_for_member(member_id, status=None, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        sql = ("SELECT c.*, t.name, t.kind, t.value, t.min_amount FROM coupons c "
               "JOIN coupon_templates t ON t.template_id=c.template_id "
               "WHERE c.member_id=?")
        args = [member_id]
        if status:
            sql += " AND c.status=?"
            args.append(status)
        rows = conn.execute(sql + " ORDER BY c.coupon_id DESC", args).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def stats(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT status,COUNT(*) c FROM coupons GROUP BY status"
                            ).fetchall()
        return {r["status"]: r["c"] for r in rows}
    finally:
        if own:
            conn.close()
