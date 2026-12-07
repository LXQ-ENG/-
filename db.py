"""SQLite schema and seed data for the ChaXu demo store."""
import os
import sqlite3
import threading
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chaxu.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    sku        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    price      REAL NOT NULL,
    category   TEXT NOT NULL,
    enabled    INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS materials (
    material_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    unit        TEXT NOT NULL,
    stock_qty   REAL NOT NULL,
    safety_qty  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS recipe (
    sku         TEXT NOT NULL,
    material_id TEXT NOT NULL,
    qty         REAL NOT NULL,
    PRIMARY KEY (sku, material_id)
);

CREATE TABLE IF NOT EXISTS orders (
    order_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    pickup_no  TEXT NOT NULL,
    channel    TEXT NOT NULL DEFAULT 'miniapp',
    status     TEXT NOT NULL,           -- PENDING / PAID / MAKING / READY / DONE / CANCELLED
    amount     REAL NOT NULL,
    created_at TEXT NOT NULL,
    paid_at    TEXT,
    done_at    TEXT
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    sku      TEXT NOT NULL,
    qty      INTEGER NOT NULL,
    sugar    TEXT NOT NULL,
    ice      TEXT NOT NULL,
    toppings TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL,
    seq_no     INTEGER NOT NULL,
    priority   INTEGER NOT NULL DEFAULT 0,
    status     TEXT NOT NULL,           -- QUEUED / MAKING / DONE
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS calls (
    call_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id    INTEGER NOT NULL,
    pickup_no  TEXT NOT NULL,
    called_at  TEXT NOT NULL,
    repeated   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS order_coupons (
    order_id  INTEGER NOT NULL,
    code      TEXT NOT NULL,
    discount  REAL NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (order_id)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

PRODUCTS = [
    ("MT001", "招牌珍珠奶茶", 16.0, "奶茶"),
    ("MT002", "芋泥波波奶茶", 19.0, "奶茶"),
    ("MT003", "生椰拿铁", 21.0, "咖啡"),
    ("FT001", "满杯百香果", 15.0, "果茶"),
    ("FT002", "茉莉柠檬茶", 13.0, "果茶"),
    ("FT003", "多肉葡萄", 23.0, "果茶"),
]

MATERIALS = [
    ("M01", "红茶底", "L", 120.0, 30.0),
    ("M02", "鲜牛奶", "L", 60.0, 20.0),
    ("M03", "珍珠", "kg", 8.0, 3.0),
    ("M04", "芋泥", "kg", 5.0, 2.0),
    ("M05", "咖啡豆", "kg", 4.0, 1.5),
    ("M06", "百香果酱", "kg", 6.0, 2.0),
    ("M07", "柠檬", "kg", 7.0, 2.5),
    ("M08", "葡萄果肉", "kg", 4.0, 1.5),
]

# 每杯用量
RECIPE = [
    ("MT001", "M01", 0.35), ("MT001", "M02", 0.15), ("MT001", "M03", 0.06),
    ("MT002", "M01", 0.30), ("MT002", "M02", 0.18), ("MT002", "M04", 0.08),
    ("MT003", "M05", 0.02), ("MT003", "M02", 0.25),
    ("FT001", "M06", 0.08), ("FT001", "M01", 0.20),
    ("FT002", "M07", 0.10), ("FT002", "M01", 0.25),
    ("FT003", "M08", 0.12), ("FT003", "M01", 0.15),
]

DEFAULTS = {
    "avg_make_seconds": "45",     # 单杯平均制作时长
    "store_name": "茶序·大学城店",
    "business_hours": "09:00-22:00",
}

_lock = threading.Lock()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(force=False):
    """Create the database and seed it. Safe to call repeatedly."""
    if force and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = connect()
    with _lock:
        conn.executescript(SCHEMA)
        cur = conn.execute("SELECT COUNT(*) AS c FROM products")
        if cur.fetchone()["c"] == 0:
            conn.executemany(
                "INSERT INTO products(sku,name,price,category) VALUES(?,?,?,?)",
                PRODUCTS)
            conn.executemany(
                "INSERT INTO materials(material_id,name,unit,stock_qty,safety_qty)"
                " VALUES(?,?,?,?,?)", MATERIALS)
            conn.executemany(
                "INSERT INTO recipe(sku,material_id,qty) VALUES(?,?,?)", RECIPE)
            conn.executemany(
                "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                list(DEFAULTS.items()))
        # 每日取餐号计数
        conn.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES('pickup_counter','0')")
        conn.commit()
        ensure_columns(conn)
    conn.close()


def ensure_columns(conn):
    """轻量迁移：给已有数据库补上后加的列。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
    if "member_id" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN member_id INTEGER")
    if "discount" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN discount REAL NOT NULL DEFAULT 0")
    conn.commit()


def next_pickup_no(conn):
    """A001, A002 ... 每天从 1 开始（演示环境按进程生命周期计数）。"""
    row = conn.execute(
        "SELECT value FROM settings WHERE key='pickup_counter'").fetchone()
    n = int(row["value"]) + 1
    conn.execute("UPDATE settings SET value=? WHERE key='pickup_counter'",
                 (str(n),))
    return "A%03d" % n


def get_setting(conn, key, default=""):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def reset_counter(conn):
    conn.execute("UPDATE settings SET value='0' WHERE key='pickup_counter'")
