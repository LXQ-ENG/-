"""会员域：注册、积分、等级、成长值、积分兑换。

等级规则（可配置）：
    普通 0 ~ 199 元      → 1 倍积分
    银卡 200 ~ 999 元    → 1.2 倍积分
    金卡 1000 ~ 4999 元  → 1.5 倍积分
    黑金 ≥ 5000 元       → 2 倍积分
"""
from __future__ import annotations

import os
import re
import sqlite3
import time

LEVELS = [
    ("NORMAL", "普通会员", 0, 1.0),
    ("SILVER", "银卡会员", 200, 1.2),
    ("GOLD", "金卡会员", 1000, 1.5),
    ("BLACK", "黑金会员", 5000, 2.0),
]

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    member_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    phone       TEXT NOT NULL UNIQUE,
    nickname    TEXT NOT NULL DEFAULT '',
    level       TEXT NOT NULL DEFAULT 'NORMAL',
    points      INTEGER NOT NULL DEFAULT 0,
    total_spent REAL NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS member_events (
    event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id  INTEGER NOT NULL,
    kind       TEXT NOT NULL,          -- REGISTER/SPEND/EARN/REDEEM/LEVEL_UP
    points     INTEGER NOT NULL DEFAULT 0,
    amount     REAL NOT NULL DEFAULT 0,
    note       TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_member_events ON member_events(member_id, event_id);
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


def level_of(total_spent):
    level = LEVELS[0][0]
    for code, _name, threshold, _rate in LEVELS:
        if total_spent >= threshold:
            level = code
    return level


def level_name(code):
    for c, name, _t, _r in LEVELS:
        if c == code:
            return name
    return code


def multiplier(level):
    for c, _n, _t, rate in LEVELS:
        if c == level:
            return rate
    return 1.0


class MemberError(Exception):
    pass


def register(phone, nickname="", conn=None):
    if not PHONE_RE.match(phone or ""):
        raise MemberError("手机号格式不正确")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        exists = conn.execute("SELECT 1 FROM members WHERE phone=?",
                              (phone,)).fetchone()
        if exists:
            raise MemberError("该手机号已注册")
        cur = conn.execute(
            "INSERT INTO members(phone,nickname,created_at,updated_at)"
            " VALUES(?,?,?,?)", (phone, nickname, now(), now()))
        mid = cur.lastrowid
        conn.execute("INSERT INTO member_events(member_id,kind,note,created_at)"
                     " VALUES(?,?,?,?)", (mid, "REGISTER", "新会员注册", now()))
        conn.commit()
        return get_by_id(mid, conn)
    finally:
        if own:
            conn.close()


def get_by_phone(phone, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM members WHERE phone=?", (phone,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def get_by_id(mid, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM members WHERE member_id=?",
                           (mid,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def add_spend(member_id, amount, note="", conn=None):
    """消费后调用：累加消费额、按等级倍率发积分、必要时升级。"""
    if amount < 0:
        raise MemberError("消费金额不能为负")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        row = conn.execute("SELECT * FROM members WHERE member_id=?",
                           (member_id,)).fetchone()
        if row is None:
            raise MemberError("会员不存在")
        old_level = row["level"]
        new_spent = round(row["total_spent"] + amount, 2)
        new_level = level_of(new_spent)
        earned = int(amount * multiplier(new_level))
        conn.execute(
            "UPDATE members SET total_spent=?, points=points+?, level=?,"
            " updated_at=? WHERE member_id=?",
            (new_spent, earned, new_level, now(), member_id))
        conn.execute(
            "INSERT INTO member_events(member_id,kind,points,amount,note,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (member_id, "SPEND", earned, amount, note or "消费", now()))
        if new_level != old_level:
            conn.execute(
                "INSERT INTO member_events(member_id,kind,note,created_at)"
                " VALUES(?,?,?,?)",
                (member_id, "LEVEL_UP", "%s → %s" % (level_name(old_level),
                                                     level_name(new_level)), now()))
        conn.commit()
        return get_by_id(member_id, conn)
    finally:
        if own:
            conn.close()


def redeem_points(member_id, points, note="积分兑换", conn=None):
    if points <= 0:
        raise MemberError("兑换积分必须大于 0")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        row = conn.execute("SELECT points FROM members WHERE member_id=?",
                           (member_id,)).fetchone()
        if row is None:
            raise MemberError("会员不存在")
        if row["points"] < points:
            raise MemberError("积分不足，当前 %d 分" % row["points"])
        conn.execute("UPDATE members SET points=points-?, updated_at=? "
                     "WHERE member_id=?", (points, now(), member_id))
        conn.execute(
            "INSERT INTO member_events(member_id,kind,points,note,created_at)"
            " VALUES(?,?,?,?,?)", (member_id, "REDEEM", -points, note, now()))
        conn.commit()
        return get_by_id(member_id, conn)
    finally:
        if own:
            conn.close()


def history(member_id, limit=50, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT * FROM member_events WHERE member_id=? ORDER BY event_id DESC "
            "LIMIT ?", (member_id, limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def top_members(limit=10, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT member_id,phone,nickname,level,points,total_spent FROM members "
            "ORDER BY total_spent DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def stats(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        total = conn.execute("SELECT COUNT(*) c FROM members").fetchone()["c"]
        by_level = {r["level"]: r["c"] for r in conn.execute(
            "SELECT level,COUNT(*) c FROM members GROUP BY level").fetchall()}
        points = conn.execute("SELECT COALESCE(SUM(points),0) s FROM members"
                              ).fetchone()["s"]
        return {"total": total, "by_level": by_level, "points_outstanding": points}
    finally:
        if own:
            conn.close()
