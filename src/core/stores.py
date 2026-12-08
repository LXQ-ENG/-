"""多门店与调拨：门店档案、分店库存、跨店调拨单。

业务规则
    1. 每家门店独立持有原料库存（store_stock），总库存 = 各店之和；
    2. 调拨单创建后为 PENDING，审批通过才真正扣减调出店、增加调入店；
    3. 调拨量不得超过调出店当前库存；
    4. 门店可设置营业状态（OPEN/CLOSED/MAINTENANCE），关闭的门店不参与调配。
"""
from __future__ import annotations

import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS stores (
    store_id  TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    region    TEXT NOT NULL DEFAULT '',
    address   TEXT NOT NULL DEFAULT '',
    capacity  INTEGER NOT NULL DEFAULT 60,
    status    TEXT NOT NULL DEFAULT 'OPEN',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS store_stock (
    store_id    TEXT NOT NULL,
    material_id TEXT NOT NULL,
    qty         REAL NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (store_id, material_id)
);
CREATE TABLE IF NOT EXISTS transfers (
    transfer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_store  TEXT NOT NULL,
    to_store    TEXT NOT NULL,
    material_id TEXT NOT NULL,
    qty         REAL NOT NULL,
    status      TEXT NOT NULL DEFAULT 'PENDING',
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    approved_at TEXT,
    operator    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_transfer_status ON transfers(status, transfer_id);
"""

STORE_SEED = [
    ("S01", "茶序·大学城店", "城南", "大学城商业街 12 号", 60),
    ("S02", "茶序·万达店", "城北", "万达广场 3 层", 80),
    ("S03", "茶序·地铁口店", "城南", "地铁 2 号线 B 口", 40),
]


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
        if conn.execute("SELECT COUNT(*) c FROM stores").fetchone()["c"] == 0:
            conn.executemany(
                "INSERT INTO stores(store_id,name,region,address,capacity,created_at)"
                " VALUES(?,?,?,?,?,?)",
                [(a, b, c, d, e, now()) for (a, b, c, d, e) in STORE_SEED])
        conn.commit()
    finally:
        if own:
            conn.close()


class StoreError(Exception):
    pass


def list_stores(region=None, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        sql = "SELECT * FROM stores"
        args = []
        if region:
            sql += " WHERE region=?"
            args.append(region)
        return [dict(r) for r in conn.execute(sql + " ORDER BY store_id", args)]
    finally:
        if own:
            conn.close()


def get_store(store_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        row = conn.execute("SELECT * FROM stores WHERE store_id=?",
                           (store_id,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def create_store(store_id, name, region="", address="", capacity=60, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        if conn.execute("SELECT 1 FROM stores WHERE store_id=?",
                        (store_id,)).fetchone():
            raise StoreError("门店编号已存在")
        conn.execute(
            "INSERT INTO stores(store_id,name,region,address,capacity,created_at)"
            " VALUES(?,?,?,?,?,?)", (store_id, name, region, address, capacity, now()))
        conn.commit()
        return get_store(store_id, conn)
    finally:
        if own:
            conn.close()


def set_status(store_id, status, conn=None):
    if status not in ("OPEN", "CLOSED", "MAINTENANCE"):
        raise StoreError("非法门店状态: %s" % status)
    own = conn is None
    conn = conn or connect()
    try:
        conn.execute("UPDATE stores SET status=? WHERE store_id=?", (status, store_id))
        conn.commit()
        return get_store(store_id, conn)
    finally:
        if own:
            conn.close()


def set_stock(store_id, material_id, qty, conn=None):
    if qty < 0:
        raise StoreError("库存不能为负")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        conn.execute(
            "INSERT INTO store_stock(store_id,material_id,qty,updated_at)"
            " VALUES(?,?,?,?) ON CONFLICT(store_id,material_id) DO UPDATE SET "
            "qty=excluded.qty, updated_at=excluded.updated_at",
            (store_id, material_id, round(qty, 3), now()))
        conn.commit()
        return {"store_id": store_id, "material_id": material_id,
                "qty": round(qty, 3)}
    finally:
        if own:
            conn.close()


def stock_of(store_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT s.material_id,m.name,s.qty,m.safety_qty FROM store_stock s "
            "JOIN materials m ON m.material_id=s.material_id "
            "WHERE s.store_id=? ORDER BY s.material_id", (store_id,)).fetchall()
        out = []
        for r in rows:
            out.append({"material_id": r["material_id"], "name": r["name"],
                        "qty": r["qty"], "safety_qty": r["safety_qty"],
                        "low": r["qty"] < r["safety_qty"]})
        return out
    finally:
        if own:
            conn.close()


def low_stock(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT s.store_id,st.name store_name,s.material_id,m.name,s.qty,"
            "m.safety_qty FROM store_stock s "
            "JOIN materials m ON m.material_id=s.material_id "
            "JOIN stores st ON st.store_id=s.store_id "
            "WHERE s.qty < m.safety_qty ORDER BY s.qty").fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def create_transfer(from_store, to_store, material_id, qty, note="",
                    operator="", conn=None):
    if qty <= 0:
        raise StoreError("调拨数量必须大于 0")
    if from_store == to_store:
        raise StoreError("调出门店与调入门店不能相同")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        for sid in (from_store, to_store):
            st = get_store(sid, conn)
            if st is None:
                raise StoreError("门店不存在: %s" % sid)
            if st["status"] != "OPEN":
                raise StoreError("门店 %s 非营业状态，不能调拨" % sid)
        row = conn.execute("SELECT qty FROM store_stock WHERE store_id=? AND "
                           "material_id=?", (from_store, material_id)).fetchone()
        available = row["qty"] if row else 0
        if available < qty:
            raise StoreError("调出店库存不足，当前 %.2f" % available)
        cur = conn.execute(
            "INSERT INTO transfers(from_store,to_store,material_id,qty,note,"
            "created_at,operator) VALUES(?,?,?,?,?,?,?)",
            (from_store, to_store, material_id, round(qty, 3), note, now(), operator))
        conn.commit()
        return get_transfer(cur.lastrowid, conn)
    finally:
        if own:
            conn.close()


def get_transfer(tid, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM transfers WHERE transfer_id=?",
                           (tid,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def approve_transfer(tid, operator="", conn=None):
    """审批通过：原子地扣减调出店、增加调入店。"""
    own = conn is None
    conn = conn or connect()
    try:
        t = get_transfer(tid, conn)
        if t is None:
            raise StoreError("调拨单不存在")
        if t["status"] != "PENDING":
            raise StoreError("调拨单状态为 %s，不能重复审批" % t["status"])
        row = conn.execute("SELECT qty FROM store_stock WHERE store_id=? AND "
                           "material_id=?", (t["from_store"], t["material_id"])).fetchone()
        if not row or row["qty"] < t["qty"]:
            raise StoreError("调出店库存不足，无法审批")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE store_stock SET qty=qty-?, updated_at=? WHERE store_id=? AND "
            "material_id=?", (t["qty"], now(), t["from_store"], t["material_id"]))
        conn.execute(
            "INSERT INTO store_stock(store_id,material_id,qty,updated_at) "
            "VALUES(?,?,?,?) ON CONFLICT(store_id,material_id) DO UPDATE SET "
            "qty=qty+excluded.qty, updated_at=excluded.updated_at",
            (t["to_store"], t["material_id"], t["qty"], now()))
        conn.execute("UPDATE transfers SET status='APPROVED', approved_at=?, "
                     "operator=? WHERE transfer_id=?", (now(), operator, tid))
        conn.commit()
        return get_transfer(tid, conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        if own:
            conn.close()


def reject_transfer(tid, operator="", conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        t = get_transfer(tid, conn)
        if t is None:
            raise StoreError("调拨单不存在")
        if t["status"] != "PENDING":
            raise StoreError("只能驳回待审批的调拨单")
        conn.execute("UPDATE transfers SET status='REJECTED', approved_at=?, "
                     "operator=? WHERE transfer_id=?", (now(), operator, tid))
        conn.commit()
        return get_transfer(tid, conn)
    finally:
        if own:
            conn.close()


def list_transfers(status=None, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        sql = "SELECT * FROM transfers"
        args = []
        if status:
            sql += " WHERE status=?"
            args.append(status)
        return [dict(r) for r in conn.execute(sql + " ORDER BY transfer_id DESC",
                                              args).fetchall()]
    finally:
        if own:
            conn.close()


def region_summary(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT region,COUNT(*) stores,SUM(capacity) capacity FROM stores "
            "GROUP BY region").fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()
