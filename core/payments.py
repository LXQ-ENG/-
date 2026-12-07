"""支付与对账：支付流水、退款、渠道对账差异。

状态机
    INIT ──confirm──> SUCCESS ──refund──> REFUNDED / PARTIAL_REFUNDED
      └──fail──> FAILED

对账
    渠道每日给一份账单（channel_bills），与本地 payments 比对：
    金额、笔数、单号三项任一不一致即记为差异，输出差异明细供财务核对。
"""
from __future__ import annotations

import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL,
    channel    TEXT NOT NULL,            -- WECHAT / ALIPAY / CASH / CARD
    amount     REAL NOT NULL,
    status     TEXT NOT NULL DEFAULT 'INIT',
    txn_id     TEXT NOT NULL DEFAULT '',
    refunded   REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    paid_at    TEXT
);
CREATE TABLE IF NOT EXISTS refunds (
    refund_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    payment_id INTEGER NOT NULL,
    amount     REAL NOT NULL,
    reason     TEXT NOT NULL DEFAULT '',
    operator   TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS channel_bills (
    bill_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    channel    TEXT NOT NULL,
    bill_date  TEXT NOT NULL,
    txn_id     TEXT NOT NULL,
    amount     REAL NOT NULL,
    order_ref  TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL,
    UNIQUE(channel, bill_date, txn_id)
);
CREATE INDEX IF NOT EXISTS idx_pay_order ON payments(order_id);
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


class PayError(Exception):
    pass


CHANNELS = ("WECHAT", "ALIPAY", "CASH", "CARD")


def create(order_id, amount, channel="WECHAT", conn=None):
    if channel not in CHANNELS:
        raise PayError("不支持的支付渠道: %s" % channel)
    if amount <= 0:
        raise PayError("支付金额必须大于 0")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        cur = conn.execute(
            "INSERT INTO payments(order_id,channel,amount,created_at) "
            "VALUES(?,?,?,?)", (order_id, channel, round(amount, 2), now()))
        conn.commit()
        return get(cur.lastrowid, conn)
    finally:
        if own:
            conn.close()


def get(payment_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM payments WHERE payment_id=?",
                           (payment_id,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def by_order(order_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT * FROM payments WHERE order_id=? "
                            "ORDER BY payment_id DESC", (order_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def confirm(payment_id, txn_id="", conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        p = get(payment_id, conn)
        if p is None:
            raise PayError("支付单不存在")
        if p["status"] == "SUCCESS":
            raise PayError("该支付单已确认，勿重复回调")
        if p["status"] != "INIT":
            raise PayError("支付单状态为 %s，不能确认" % p["status"])
        conn.execute("UPDATE payments SET status='SUCCESS', txn_id=?, paid_at=? "
                     "WHERE payment_id=?", (txn_id, now(), payment_id))
        conn.commit()
        return get(payment_id, conn)
    finally:
        if own:
            conn.close()


def fail(payment_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        conn.execute("UPDATE payments SET status='FAILED' WHERE payment_id=? "
                     "AND status='INIT'", (payment_id,))
        conn.commit()
        return get(payment_id, conn)
    finally:
        if own:
            conn.close()


def refund(payment_id, amount, reason="", operator="", conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        p = get(payment_id, conn)
        if p is None:
            raise PayError("支付单不存在")
        if p["status"] not in ("SUCCESS", "PARTIAL_REFUNDED"):
            raise PayError("只有支付成功的订单可以退款")
        remain = round(p["amount"] - p["refunded"], 2)
        if amount <= 0 or amount > remain + 1e-6:
            raise PayError("退款金额不合法，最多可退 %.2f 元" % remain)
        conn.execute(
            "INSERT INTO refunds(payment_id,amount,reason,operator,created_at)"
            " VALUES(?,?,?,?,?)",
            (payment_id, round(amount, 2), reason, operator, now()))
        new_refunded = round(p["refunded"] + amount, 2)
        status = "REFUNDED" if new_refunded >= p["amount"] - 1e-6 else "PARTIAL_REFUNDED"
        conn.execute("UPDATE payments SET refunded=?, status=? WHERE payment_id=?",
                     (new_refunded, status, payment_id))
        conn.commit()
        return get(payment_id, conn)
    finally:
        if own:
            conn.close()


def refunds_of(payment_id, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT * FROM refunds WHERE payment_id=? "
                            "ORDER BY refund_id", (payment_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def import_bill(channel, bill_date, rows, conn=None):
    """导入渠道账单；rows=[{txn_id, amount, order_ref}]，按 txn_id 幂等。"""
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        added = 0
        for r in rows:
            txn = str(r.get("txn_id", "")).strip()
            if not txn:
                continue
            cur = conn.execute(
                "INSERT OR IGNORE INTO channel_bills(channel,bill_date,txn_id,"
                "amount,order_ref,imported_at) VALUES(?,?,?,?,?,?)",
                (channel, bill_date, txn, float(r.get("amount", 0)),
                 str(r.get("order_ref", "")), now()))
            added += cur.rowcount
        conn.commit()
        return {"channel": channel, "bill_date": bill_date,
                "rows": len(rows), "imported": added}
    finally:
        if own:
            conn.close()


def reconcile(channel, bill_date, conn=None):
    """本地支付流水 vs 渠道账单，返回差异明细。"""
    own = conn is None
    conn = conn or connect()
    try:
        local = conn.execute(
            "SELECT payment_id,amount,txn_id,order_id FROM payments "
            "WHERE channel=? AND status IN ('SUCCESS','PARTIAL_REFUNDED','REFUNDED') "
            "AND substr(COALESCE(paid_at,created_at),1,10)=?",
            (channel, bill_date)).fetchall()
        bills = conn.execute(
            "SELECT txn_id,amount,order_ref FROM channel_bills "
            "WHERE channel=? AND bill_date=?", (channel, bill_date)).fetchall()
        local_by_txn = {r["txn_id"]: r for r in local if r["txn_id"]}
        bill_txns = {r["txn_id"] for r in bills}
        missing_in_bill = [dict(r) for r in local
                           if r["txn_id"] and r["txn_id"] not in bill_txns]
        missing_locally = [dict(r) for r in bills
                           if r["txn_id"] not in local_by_txn]
        amount_mismatch = []
        for r in bills:
            loc = local_by_txn.get(r["txn_id"])
            if loc and abs(float(loc["amount"]) - float(r["amount"])) > 0.001:
                amount_mismatch.append({"txn_id": r["txn_id"],
                                        "local": loc["amount"],
                                        "bill": r["amount"]})
        local_total = round(sum(float(r["amount"]) for r in local), 2)
        bill_total = round(sum(float(r["amount"]) for r in bills), 2)
        return {
            "channel": channel, "bill_date": bill_date,
            "local_count": len(local), "local_total": local_total,
            "bill_count": len(bills), "bill_total": bill_total,
            "diff_total": round(bill_total - local_total, 2),
            "missing_in_bill": missing_in_bill,
            "missing_locally": missing_locally,
            "amount_mismatch": amount_mismatch,
            "balanced": not (missing_in_bill or missing_locally or amount_mismatch),
        }
    finally:
        if own:
            conn.close()


def daily_summary(date, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT channel,COUNT(*) c,COALESCE(SUM(amount),0) s,"
            "COALESCE(SUM(refunded),0) r FROM payments "
            "WHERE status IN ('SUCCESS','PARTIAL_REFUNDED','REFUNDED') "
            "AND substr(COALESCE(paid_at,created_at),1,10)=? GROUP BY channel",
            (date,)).fetchall()
        out = {r["channel"]: {"count": r["c"], "amount": round(r["s"], 2),
                              "refunded": round(r["r"], 2)} for r in rows}
        out["_total"] = {
            "count": sum(v["count"] for k, v in out.items() if k != "_total"),
            "amount": round(sum(v["amount"] for k, v in out.items()
                                if k != "_total"), 2),
            "refunded": round(sum(v["refunded"] for k, v in out.items()
                                  if k != "_total"), 2),
        }
        return out
    finally:
        if own:
            conn.close()
