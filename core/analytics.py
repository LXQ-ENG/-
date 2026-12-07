"""经营分析：复购率、时段热力、商品关联（同单购买）、客单价分层。

数据来源：orders / order_items / members。全部按"已支付订单"口径统计。
"""
from __future__ import annotations

import os
import sqlite3
import time
from collections import Counter, defaultdict
from itertools import combinations

PAID = "('MAKING','READY','DONE')"


def db_path():
    return os.environ.get("CHAXU_DB", os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chaxu.db"))


def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def repurchase(days=30, conn=None):
    """复购率 = 下单 ≥2 次的会员 / 下过单的会员。"""
    own = conn is None
    conn = conn or connect()
    try:
        since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
        rows = conn.execute(
            "SELECT member_id, COUNT(*) c FROM orders WHERE member_id IS NOT NULL "
            "AND status IN %s AND substr(created_at,1,10)>=? GROUP BY member_id" % PAID,
            (since,)).fetchall()
        buyers = len(rows)
        repeat = sum(1 for r in rows if r["c"] >= 2)
        return {"days": days, "buyers": buyers, "repeat_buyers": repeat,
                "repurchase_rate": round(repeat / buyers, 4) if buyers else 0.0}
    finally:
        if own:
            conn.close()


def hour_heatmap(day=None, conn=None):
    """某天各小时的订单数/杯数，用于热力图。"""
    own = conn is None
    conn = conn or connect()
    try:
        day = day or time.strftime("%Y-%m-%d")
        rows = conn.execute(
            "SELECT CAST(substr(created_at,12,2) AS INTEGER) h, COUNT(*) c, "
            "COALESCE(SUM(amount),0) s FROM orders WHERE substr(created_at,1,10)=? "
            "AND status IN %s GROUP BY h" % PAID, (day,)).fetchall()
        cups = conn.execute(
            "SELECT CAST(substr(o.created_at,12,2) AS INTEGER) h, "
            "COALESCE(SUM(i.qty),0) q FROM order_items i JOIN orders o "
            "ON o.order_id=i.order_id WHERE substr(o.created_at,1,10)=? "
            "AND o.status IN %s GROUP BY h" % PAID, (day,)).fetchall()
        cup_map = {r["h"]: r["q"] for r in cups}
        return [{"hour": r["h"], "orders": r["c"], "revenue": round(r["s"], 2),
                 "cups": cup_map.get(r["h"], 0)} for r in rows]
    finally:
        if own:
            conn.close()


def basket_affinity(days=30, top=10, conn=None):
    """同单商品组合频次：{("MT001","MT002"): 次数}。"""
    own = conn is None
    conn = conn or connect()
    try:
        since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
        rows = conn.execute(
            "SELECT o.order_id, i.sku FROM order_items i JOIN orders o "
            "ON o.order_id=i.order_id WHERE o.status IN %s AND "
            "substr(o.created_at,1,10)>=?" % PAID, (since,)).fetchall()
        by_order = defaultdict(set)
        for r in rows:
            by_order[r["order_id"]].add(r["sku"])
        counter = Counter()
        for skus in by_order.values():
            for a, b in combinations(sorted(skus), 2):
                counter[(a, b)] += 1
        return [{"pair": list(k), "count": v}
                for k, v in counter.most_common(top)]
    finally:
        if own:
            conn.close()


def ticket_distribution(days=30, conn=None):
    """客单价分层：<15、15~20、20~30、≥30 各多少单。"""
    own = conn is None
    conn = conn or connect()
    try:
        since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
        rows = conn.execute(
            "SELECT amount FROM orders WHERE status IN %s AND "
            "substr(created_at,1,10)>=?" % PAID, (since,)).fetchall()
        buckets = {"<15": 0, "15-20": 0, "20-30": 0, ">=30": 0}
        for r in rows:
            a = float(r["amount"])
            if a < 15:
                buckets["<15"] += 1
            elif a < 20:
                buckets["15-20"] += 1
            elif a < 30:
                buckets["20-30"] += 1
            else:
                buckets[">=30"] += 1
        total = len(rows)
        return {"days": days, "orders": total,
                "buckets": buckets,
                "avg_ticket": round(sum(float(r["amount"]) for r in rows) / total, 2)
                if total else 0.0}
    finally:
        if own:
            conn.close()


def overview(days=30, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        return {"repurchase": repurchase(days, conn),
                "heatmap": hour_heatmap(conn=conn),
                "affinity": basket_affinity(days, conn=conn),
                "tickets": ticket_distribution(days, conn)}
    finally:
        if own:
            conn.close()
