"""数据导出：把订单、报表、评价导出为 CSV/JSON，并打包成 zip。

用法：
    python tools/export.py --date 2026-12-07 --out exports/
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
import time
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

DB = os.environ.get("CHAXU_DB", os.path.join(BASE, "chaxu.db"))


def connect():
    conn = sqlite3.connect(DB, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _write_csv(path, headers, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        for r in rows:
            w.writerow([r[h] if isinstance(r, dict) else r[i]
                        for i, h in enumerate(headers)])
    return path


def export_orders(date, out_dir):
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT o.order_id,o.pickup_no,o.channel,o.status,o.amount,"
            "o.created_at,o.paid_at,o.done_at,(SELECT COUNT(*) FROM order_items i "
            "WHERE i.order_id=o.order_id) items FROM orders o "
            "WHERE substr(o.created_at,1,10)=? ORDER BY o.order_id", (date,)).fetchall()
        rows = [dict(r) for r in rows]
    finally:
        conn.close()
    path = os.path.join(out_dir, "orders_%s.csv" % date)
    return _write_csv(path, ["order_id", "pickup_no", "channel", "status", "amount",
                             "created_at", "paid_at", "done_at", "items"], rows)


def export_items(date, out_dir):
    conn = connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT i.order_id,i.sku,p.name,i.qty,i.sugar,i.ice FROM order_items i "
            "JOIN orders o ON o.order_id=i.order_id JOIN products p ON p.sku=i.sku "
            "WHERE substr(o.created_at,1,10)=? ORDER BY i.order_id", (date,)).fetchall()]
    finally:
        conn.close()
    path = os.path.join(out_dir, "items_%s.csv" % date)
    return _write_csv(path, ["order_id", "sku", "name", "qty", "sugar", "ice"], rows)


def export_reports(date, out_dir):
    conn = connect()
    try:
        daily = conn.execute("SELECT * FROM report_daily WHERE business_date=?",
                             (date,)).fetchone()
        daily = dict(daily) if daily else {}
        hourly = [dict(r) for r in conn.execute(
            "SELECT * FROM report_hourly WHERE business_date=? ORDER BY hour",
            (date,)).fetchall()]
        products = [dict(r) for r in conn.execute(
            "SELECT * FROM report_product WHERE business_date=? ORDER BY qty DESC",
            (date,)).fetchall()]
    finally:
        conn.close()
    path = os.path.join(out_dir, "reports_%s.json" % date)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"daily": daily, "hourly": hourly, "products": products},
                  f, ensure_ascii=False, indent=2)
    return path


def export_feedback(out_dir):
    conn = connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT feedback_id,store_id,sku,rating,tags,comment,created_at "
            "FROM feedback ORDER BY feedback_id DESC LIMIT 500").fetchall()]
    finally:
        conn.close()
    path = os.path.join(out_dir, "feedback.csv")
    return _write_csv(path, ["feedback_id", "store_id", "sku", "rating", "tags",
                             "comment", "created_at"], rows)


def pack(files, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            if os.path.exists(f):
                z.write(f, os.path.basename(f))
    return zip_path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--out", default=os.path.join(BASE, "exports"))
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    files = [
        export_orders(args.date, args.out),
        export_items(args.date, args.out),
        export_reports(args.date, args.out),
        export_feedback(args.out),
    ]
    zip_path = pack(files, os.path.join(args.out, "chaxu_export_%s.zip" % args.date))
    print("导出完成：")
    for f in files:
        print("  ", f, os.path.getsize(f), "B")
    print("  打包:", zip_path, os.path.getsize(zip_path), "B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
