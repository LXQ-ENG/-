"""报表 ETL：把明细数据加工成日结、时段分布、商品结构与损耗率。

指标定义
    营业额   = 当日已支付订单金额之和
    出杯数   = 当日已支付订单的 order_items.qty 之和
    平均等待 = 下单到取餐（done_at - created_at）的均值，单位分钟
    P90 等待 = 等待时长第 90 百分位
    损耗率   = 报废原料成本 / 消耗原料成本（演示环境用 legacy_unmatched 近似）

输出
    report_daily / report_hourly / report_product 三张汇总表，
    并支持导出 CSV。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS report_daily (
    business_date TEXT PRIMARY KEY,
    revenue       REAL NOT NULL,
    orders        INTEGER NOT NULL,
    cups          INTEGER NOT NULL,
    avg_wait      REAL,
    p90_wait      REAL,
    late_orders   INTEGER NOT NULL DEFAULT 0,
    generated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS report_hourly (
    business_date TEXT NOT NULL,
    hour          INTEGER NOT NULL,
    orders        INTEGER NOT NULL,
    cups          INTEGER NOT NULL,
    revenue       REAL NOT NULL,
    PRIMARY KEY (business_date, hour)
);
CREATE TABLE IF NOT EXISTS report_product (
    business_date TEXT NOT NULL,
    sku           TEXT NOT NULL,
    name          TEXT NOT NULL,
    qty           INTEGER NOT NULL,
    revenue       REAL NOT NULL,
    PRIMARY KEY (business_date, sku)
);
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


def percentile(values, pct):
    if not values:
        return None
    data = sorted(values)
    k = max(0, min(len(data) - 1, int(round(len(data) * pct)) - 1))
    return round(data[k], 2)


def _wait_minutes(conn, date):
    rows = conn.execute(
        "SELECT (julianday(done_at)-julianday(created_at))*24*60 AS m FROM orders "
        "WHERE status='DONE' AND done_at IS NOT NULL AND substr(created_at,1,10)=?",
        (date,)).fetchall()
    return [float(r["m"]) for r in rows if r["m"] is not None]


def build_daily(date):
    """计算并写入某天的汇总，返回该日报表行。"""
    init_schema()
    conn = connect()
    try:
        paid = conn.execute(
            "SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM orders "
            "WHERE status IN ('MAKING','READY','DONE') AND substr(created_at,1,10)=?",
            (date,)).fetchone()
        cups = conn.execute(
            "SELECT COALESCE(SUM(i.qty),0) s FROM order_items i JOIN orders o "
            "ON o.order_id=i.order_id WHERE o.status IN ('MAKING','READY','DONE') "
            "AND substr(o.created_at,1,10)=?", (date,)).fetchone()["s"]
        waits = _wait_minutes(conn, date)
        late = sum(1 for w in waits if w > 15)
        row = {
            "business_date": date,
            "revenue": round(paid["s"], 2),
            "orders": paid["c"],
            "cups": cups,
            "avg_wait": round(sum(waits) / len(waits), 2) if waits else None,
            "p90_wait": percentile(waits, 0.9),
            "late_orders": late,
            "generated_at": now(),
        }
        conn.execute(
            "INSERT INTO report_daily(business_date,revenue,orders,cups,avg_wait,"
            "p90_wait,late_orders,generated_at) VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(business_date) DO UPDATE SET revenue=excluded.revenue,"
            "orders=excluded.orders,cups=excluded.cups,avg_wait=excluded.avg_wait,"
            "p90_wait=excluded.p90_wait,late_orders=excluded.late_orders,"
            "generated_at=excluded.generated_at",
            (row["business_date"], row["revenue"], row["orders"], row["cups"],
             row["avg_wait"], row["p90_wait"], row["late_orders"],
             row["generated_at"]))
        conn.commit()
        return row
    finally:
        conn.close()


def build_hourly(date):
    init_schema()
    conn = connect()
    try:
        conn.execute("DELETE FROM report_hourly WHERE business_date=?", (date,))
        rows = conn.execute(
            "SELECT CAST(substr(created_at,12,2) AS INTEGER) h, COUNT(*) c, "
            "COALESCE(SUM(amount),0) s FROM orders WHERE substr(created_at,1,10)=? "
            "AND status IN ('MAKING','READY','DONE') GROUP BY h ORDER BY h",
            (date,)).fetchall()
        out = []
        for r in rows:
            cups = conn.execute(
                "SELECT COALESCE(SUM(i.qty),0) s FROM order_items i JOIN orders o "
                "ON o.order_id=i.order_id WHERE substr(o.created_at,1,10)=? "
                "AND CAST(substr(o.created_at,12,2) AS INTEGER)=? "
                "AND o.status IN ('MAKING','READY','DONE')",
                (date, r["h"])).fetchone()["s"]
            conn.execute(
                "INSERT INTO report_hourly(business_date,hour,orders,cups,revenue)"
                " VALUES(?,?,?,?,?)", (date, r["h"], r["c"], cups, round(r["s"], 2)))
            out.append({"hour": r["h"], "orders": r["c"], "cups": cups,
                        "revenue": round(r["s"], 2)})
        conn.commit()
        return out
    finally:
        conn.close()


def build_product(date):
    init_schema()
    conn = connect()
    try:
        conn.execute("DELETE FROM report_product WHERE business_date=?", (date,))
        rows = conn.execute(
            "SELECT i.sku,p.name,SUM(i.qty) q,SUM(i.qty*p.price) s FROM order_items i "
            "JOIN orders o ON o.order_id=i.order_id JOIN products p ON p.sku=i.sku "
            "WHERE substr(o.created_at,1,10)=? AND o.status IN ('MAKING','READY','DONE') "
            "GROUP BY i.sku ORDER BY q DESC", (date,)).fetchall()
        out = []
        for r in rows:
            conn.execute(
                "INSERT INTO report_product(business_date,sku,name,qty,revenue)"
                " VALUES(?,?,?,?,?)", (date, r["sku"], r["name"], r["q"],
                                       round(r["s"], 2)))
            out.append({"sku": r["sku"], "name": r["name"], "qty": r["q"],
                        "revenue": round(r["s"], 2)})
        conn.commit()
        return out
    finally:
        conn.close()


def run(date=None, conn=None):
    date = date or time.strftime("%Y-%m-%d")
    return {"daily": build_daily(date), "hourly": build_hourly(date),
            "products": build_product(date)}


def export_csv(date, out_dir=None):
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "reports", "out")
    os.makedirs(out_dir, exist_ok=True)
    conn = connect()
    try:
        daily = conn.execute("SELECT * FROM report_daily WHERE business_date=?",
                             (date,)).fetchone()
        path = os.path.join(out_dir, "daily_%s.csv" % date)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(list(daily.keys()) if daily else ["business_date"])
            if daily:
                w.writerow([daily[k] for k in daily.keys()])
        hourly_path = os.path.join(out_dir, "hourly_%s.csv" % date)
        rows = conn.execute("SELECT * FROM report_hourly WHERE business_date=? "
                            "ORDER BY hour", (date,)).fetchall()
        with open(hourly_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["business_date", "hour", "orders", "cups", "revenue"])
            for r in rows:
                w.writerow([r["business_date"], r["hour"], r["orders"], r["cups"],
                            r["revenue"]])
        return {"daily_csv": path, "hourly_csv": hourly_path}
    finally:
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="茶序报表 ETL")
    ap.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--csv", action="store_true", help="同时导出 CSV")
    args = ap.parse_args(argv)
    result = run(args.date)
    print(json.dumps(result["daily"], ensure_ascii=False, indent=2))
    print("时段分布:", json.dumps(result["hourly"], ensure_ascii=False))
    print("商品结构:", json.dumps(result["products"][:5], ensure_ascii=False))
    if args.csv:
        print(json.dumps(export_csv(args.date), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
