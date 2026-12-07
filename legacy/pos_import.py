"""遗留系统适配：把旧 POS 导出的 CSV 导入茶序，并给出对账报告。

旧 POS（单机版收银软件）每天导出一个 CSV，字段：
    单号,营业日,时间,商品名称,数量,单价,金额,支付方式

要求
    1. 只读接入：只导入，不回写旧系统；
    2. 幂等：同一文件导入多次，订单数不变（按 单号+营业日 去重）；
    3. 可追溯：每次导入记一条 legacy_imports，并保留原始行；
    4. 对账：按营业日比较"旧 POS 金额"与"茶序金额"，输出差异明细。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
import time

LEGACY_HEADER = ["单号", "营业日", "时间", "商品名称", "数量", "单价", "金额", "支付方式"]

# 旧系统商品名 → 茶序 SKU（精确映射）
NAME_MAP = {
    "珍珠奶茶": "MT001",
    "珍珠奶茶(大)": "MT001",
    "芋泥波波": "MT002",
    "生椰拿铁": "MT003",
    "百香果茶": "FT001",
    "柠檬茶": "FT002",
    "葡萄果茶": "FT003",
}

# 模糊匹配关键字（旧数据命名不统一时兜底）
NAME_HINTS = [
    ("珍珠", "MT001"), ("芋", "MT002"), ("拿铁", "MT003"), ("咖啡", "MT003"),
    ("百香", "FT001"), ("柠檬", "FT002"), ("葡萄", "FT003"),
]

PAY_MAP = {"现金": "CASH", "微信": "WECHAT", "支付宝": "ALIPAY", "刷卡": "CARD"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS legacy_imports (
    import_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT NOT NULL,
    checksum    TEXT NOT NULL,
    business_date TEXT NOT NULL,
    total_rows  INTEGER NOT NULL,
    imported    INTEGER NOT NULL,
    skipped     INTEGER NOT NULL,
    unmatched   INTEGER NOT NULL,
    amount      REAL NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS legacy_orders (
    legacy_no   TEXT NOT NULL,
    business_date TEXT NOT NULL,
    order_id    INTEGER NOT NULL,
    amount      REAL NOT NULL,
    pay_method  TEXT,
    raw_line    TEXT,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (legacy_no, business_date)
);
CREATE TABLE IF NOT EXISTS legacy_unmatched (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    business_date TEXT NOT NULL,
    product_name TEXT NOT NULL,
    qty         REAL NOT NULL,
    amount      REAL NOT NULL,
    created_at  TEXT NOT NULL
);
"""


def db_path():
    return os.environ.get(
        "CHAXU_DB", os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "chaxu.db"))


def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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


# --------------------------------------------------------------------- 解析
def map_sku(name):
    """旧系统商品名 → SKU；匹配不到返回 None。"""
    name = (name or "").strip()
    if name in NAME_MAP:
        return NAME_MAP[name]
    for key, sku in NAME_HINTS:
        if key in name:
            return sku
    return None


def parse(rows):
    """把 CSV 行规整成 dict 列表，同时收集错误行。"""
    parsed, errors = [], []
    for idx, row in enumerate(rows, start=2):     # 2 = 表头之后
        try:
            legacy_no = (row["单号"] or "").strip()
            date = (row["营业日"] or "").strip()
            name = (row["商品名称"] or "").strip()
            qty = float(row["数量"])
            amount = float(row["金额"])
            if not legacy_no or not date:
                raise ValueError("单号或营业日为空")
            if qty <= 0:
                raise ValueError("数量必须为正")
            parsed.append({
                "line": idx, "legacy_no": legacy_no, "business_date": date,
                "time": (row.get("时间") or "").strip(),
                "product_name": name, "qty": qty,
                "price": float(row.get("单价") or 0), "amount": amount,
                "pay_method": PAY_MAP.get((row.get("支付方式") or "").strip(), "OTHER"),
                "sku": map_sku(name),
                "raw": json.dumps(row, ensure_ascii=False),
            })
        except (KeyError, TypeError, ValueError) as exc:
            errors.append({"line": idx, "error": str(exc), "raw": dict(row)})
    return parsed, errors


def checksum_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------- 导入
def import_rows(conn, rows, filename, business_date, dry_run=False):
    """幂等导入：已存在 (单号,营业日) 的直接跳过。"""
    init_schema(conn)
    stats = {"total": len(rows), "imported": 0, "skipped": 0, "unmatched": 0,
             "amount": 0.0, "orders": {}}
    for r in rows:
        exists = conn.execute(
            "SELECT 1 FROM legacy_orders WHERE legacy_no=? AND business_date=?",
            (r["legacy_no"], r["business_date"])).fetchone()
        if exists:
            stats["skipped"] += 1
            continue
        if r["sku"] is None:
            stats["unmatched"] += 1
            if not dry_run:
                conn.execute(
                    "INSERT INTO legacy_unmatched(business_date,product_name,qty,"
                    "amount,created_at) VALUES(?,?,?,?,?)",
                    (r["business_date"], r["product_name"], r["qty"],
                     r["amount"], now()))
            continue
        # 同一单号的多行合并成一张订单
        order = stats["orders"].get(r["legacy_no"])
        if order is None:
            if not dry_run:
                cur = conn.execute(
                    "INSERT INTO orders(pickup_no,channel,status,amount,created_at,"
                    "paid_at,done_at) VALUES(?,?,?,?,?,?,?)",
                    ("L" + r["legacy_no"][-4:], "legacy", "DONE", 0.0,
                     r["business_date"] + " " + (r["time"] or "00:00:00"),
                     r["business_date"] + " " + (r["time"] or "00:00:00"),
                     r["business_date"] + " " + (r["time"] or "00:00:00")))
                order = {"order_id": cur.lastrowid, "amount": 0.0}
            else:
                order = {"order_id": None, "amount": 0.0}
            stats["orders"][r["legacy_no"]] = order
        order["amount"] += r["amount"]
        if not dry_run:
            conn.execute(
                "INSERT INTO order_items(order_id,sku,qty,sugar,ice,toppings)"
                " VALUES(?,?,?,?,?,?)",
                (order["order_id"], r["sku"], int(r["qty"]), "未知", "未知",
                 "legacy"))
            conn.execute("UPDATE orders SET amount=? WHERE order_id=?",
                         (round(order["amount"], 2), order["order_id"]))
        stats["imported"] += 1
        stats["amount"] += r["amount"]

    if not dry_run:
        for legacy_no, info in stats["orders"].items():
            conn.execute(
                "INSERT INTO legacy_orders(legacy_no,business_date,order_id,amount,"
                "pay_method,raw_line,created_at) VALUES(?,?,?,?,?,?,?)",
                (legacy_no, business_date, info["order_id"],
                 round(info["amount"], 2), "", "", now()))
        conn.execute(
            "INSERT INTO legacy_imports(filename,checksum,business_date,total_rows,"
            "imported,skipped,unmatched,amount,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (filename, checksum_of(filename) if os.path.exists(filename) else "",
             business_date, stats["total"], stats["imported"], stats["skipped"],
             stats["unmatched"], round(stats["amount"], 2), now()))
        conn.commit()
    return stats


def import_file(path, dry_run=False):
    init_schema()
    conn = connect()
    try:
        with io.open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            missing = [h for h in LEGACY_HEADER if h not in (reader.fieldnames or [])]
            if missing:
                raise ValueError("CSV 缺少列: %s" % ", ".join(missing))
            rows, errors = parse(reader)
        date = rows[0]["business_date"] if rows else time.strftime("%Y-%m-%d")
        stats = import_rows(conn, rows, path, date, dry_run=dry_run)
        stats["errors"] = errors
        return stats
    finally:
        conn.close()


# --------------------------------------------------------------------- 对账
def reconcile(business_date):
    """比较旧 POS 与茶序同日金额，返回差异明细。"""
    conn = connect()
    try:
        legacy = conn.execute(
            "SELECT COALESCE(SUM(amount),0) s, COUNT(*) c FROM legacy_orders "
            "WHERE business_date=?", (business_date,)).fetchone()
        new = conn.execute(
            "SELECT COALESCE(SUM(amount),0) s, COUNT(*) c FROM orders "
            "WHERE substr(created_at,1,10)=? AND status IN ('MAKING','READY','DONE')",
            (business_date,)).fetchone()
        unmatched = conn.execute(
            "SELECT product_name,SUM(qty) q,SUM(amount) a FROM legacy_unmatched "
            "WHERE business_date=? GROUP BY product_name", (business_date,)).fetchall()
        return {
            "business_date": business_date,
            "legacy_orders": legacy["c"], "legacy_amount": round(legacy["s"], 2),
            "new_orders": new["c"], "new_amount": round(new["s"], 2),
            "diff_amount": round(new["s"] - legacy["s"], 2),
            "unmatched": [dict(r) for r in unmatched],
        }
    finally:
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="旧 POS CSV 导入与对账")
    ap.add_argument("--csv", required=True, help="旧 POS 导出的 CSV 路径")
    ap.add_argument("--dry-run", action="store_true", help="只统计不写库")
    ap.add_argument("--reconcile", help="按营业日输出对账报告，如 2026-12-01")
    args = ap.parse_args(argv)

    stats = import_file(args.csv, dry_run=args.dry_run)
    print(json.dumps({k: v for k, v in stats.items() if k != "orders"},
                     ensure_ascii=False, indent=2))
    if stats["errors"]:
        print("解析错误 %d 行，前 3 条：" % len(stats["errors"]))
        for e in stats["errors"][:3]:
            print("  行 %s: %s" % (e["line"], e["error"]))
    if args.reconcile:
        print(json.dumps(reconcile(args.reconcile), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
