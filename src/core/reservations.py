"""预约自提：时段容量、预约、取消、到店签到。

规则
    1. 门店按 30 分钟切分时段，每个时段有容量上限；
    2. 预约时校验会员存在、时段未过期、剩余名额 > 0；
    3. 取消后释放名额；签到后状态为 CHECKED_IN，可参与出杯统计；
    4. 同一会员同一时段只能有一张有效预约。
"""
from __future__ import annotations

import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservation_slots (
    slot_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id  TEXT NOT NULL,
    day       TEXT NOT NULL,
    start_at  TEXT NOT NULL,
    end_at    TEXT NOT NULL,
    capacity  INTEGER NOT NULL DEFAULT 10,
    booked    INTEGER NOT NULL DEFAULT 0,
    UNIQUE(store_id, start_at)
);
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id      INTEGER NOT NULL,
    store_id       TEXT NOT NULL,
    slot_id        INTEGER NOT NULL,
    status         TEXT NOT NULL DEFAULT 'BOOKED',
    note           TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    checked_in_at  TEXT,
    cancelled_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_res_member ON reservations(member_id, status);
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


class ReserveError(Exception):
    pass


def make_slots(store_id, day, start_hour=10, end_hour=21, capacity=10,
               step_minutes=30, conn=None):
    """为某门店某天生成营业时段（幂等）。"""
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        created = 0
        t = start_hour * 60
        end = end_hour * 60
        while t + step_minutes <= end:
            h1, m1 = divmod(t, 60)
            h2, m2 = divmod(t + step_minutes, 60)
            start_at = "%s %02d:%02d:00" % (day, h1, m1)
            end_at = "%s %02d:%02d:00" % (day, h2, m2)
            cur = conn.execute(
                "INSERT OR IGNORE INTO reservation_slots(store_id,day,start_at,"
                "end_at,capacity) VALUES(?,?,?,?,?)",
                (store_id, day, start_at, end_at, capacity))
            created += cur.rowcount
            t += step_minutes
        conn.commit()
        return created
    finally:
        if own:
            conn.close()


def availability(store_id, day, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        rows = conn.execute(
            "SELECT slot_id,start_at,end_at,capacity,booked FROM reservation_slots "
            "WHERE store_id=? AND day=? ORDER BY start_at", (store_id, day)).fetchall()
        out = []
        for r in rows:
            remain = r["capacity"] - r["booked"]
            out.append({"slot_id": r["slot_id"], "start_at": r["start_at"],
                        "end_at": r["end_at"], "capacity": r["capacity"],
                        "booked": r["booked"], "remain": remain,
                        "available": remain > 0 and r["start_at"] > now()})
        return out
    finally:
        if own:
            conn.close()


def book(member_id, store_id, slot_id, note="", conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        slot = conn.execute("SELECT * FROM reservation_slots WHERE slot_id=?",
                            (slot_id,)).fetchone()
        if slot is None:
            raise ReserveError("时段不存在")
        if slot["store_id"] != store_id:
            raise ReserveError("时段与门店不匹配")
        if slot["start_at"] <= now():
            raise ReserveError("该时段已过期")
        if slot["booked"] >= slot["capacity"]:
            raise ReserveError("该时段已约满")
        exists = conn.execute(
            "SELECT 1 FROM reservations WHERE member_id=? AND slot_id=? AND "
            "status='BOOKED'", (member_id, slot_id)).fetchone()
        if exists:
            raise ReserveError("您已预约该时段")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE reservation_slots SET booked=booked+1 WHERE slot_id=?",
                     (slot_id,))
        cur = conn.execute(
            "INSERT INTO reservations(member_id,store_id,slot_id,note,created_at)"
            " VALUES(?,?,?,?,?)", (member_id, store_id, slot_id, note, now()))
        conn.commit()
        return get(cur.lastrowid, conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        if own:
            conn.close()


def get(reservation_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute(
            "SELECT r.*,s.start_at,s.end_at FROM reservations r "
            "JOIN reservation_slots s ON s.slot_id=r.slot_id "
            "WHERE r.reservation_id=?", (reservation_id,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def cancel(reservation_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        r = get(reservation_id, conn)
        if r is None:
            raise ReserveError("预约不存在")
        if r["status"] != "BOOKED":
            raise ReserveError("预约状态为 %s，不能取消" % r["status"])
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE reservations SET status='CANCELLED', cancelled_at=? "
                     "WHERE reservation_id=?", (now(), reservation_id))
        conn.execute("UPDATE reservation_slots SET booked=MAX(0,booked-1) "
                     "WHERE slot_id=?", (r["slot_id"],))
        conn.commit()
        return get(reservation_id, conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        if own:
            conn.close()


def check_in(reservation_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        r = get(reservation_id, conn)
        if r is None:
            raise ReserveError("预约不存在")
        if r["status"] != "BOOKED":
            raise ReserveError("只有待使用的预约可以签到")
        conn.execute("UPDATE reservations SET status='CHECKED_IN', checked_in_at=? "
                     "WHERE reservation_id=?", (now(), reservation_id))
        conn.commit()
        return get(reservation_id, conn)
    finally:
        if own:
            conn.close()


def list_member(member_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT r.*,s.start_at,s.end_at FROM reservations r "
            "JOIN reservation_slots s ON s.slot_id=r.slot_id "
            "WHERE r.member_id=? ORDER BY s.start_at DESC", (member_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def stats(day, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT COUNT(*) c,SUM(capacity) cap,SUM(booked) bk FROM reservation_slots "
            "WHERE day=?", (day,)).fetchone()
        status = conn.execute(
            "SELECT r.status,COUNT(*) c FROM reservations r "
            "JOIN reservation_slots s ON s.slot_id=r.slot_id WHERE s.day=? "
            "GROUP BY r.status", (day,)).fetchall()
        return {"day": day, "slots": rows["c"], "capacity": rows["cap"] or 0,
                "booked": rows["bk"] or 0,
                "by_status": {r["status"]: r["c"] for r in status}}
    finally:
        if own:
            conn.close()
