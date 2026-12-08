"""顾客评价与满意度：评分、标签、文字评价、按门店/商品的满意度统计。"""
from __future__ import annotations

import os
import sqlite3
import time

TAGS = ["口味好", "出餐快", "服务好", "包装干净", "性价比高", "太甜", "太慢", "冰太多"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id    INTEGER,
    store_id    TEXT,
    sku         TEXT,
    member_id   INTEGER,
    rating      INTEGER NOT NULL,
    tags        TEXT NOT NULL DEFAULT '',
    comment     TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_store ON feedback(store_id, created_at);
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


class FeedbackError(Exception):
    pass


def create(rating, order_id=None, store_id=None, sku=None, member_id=None,
           tags=None, comment="", conn=None):
    if not isinstance(rating, int) or not (1 <= rating <= 5):
        raise FeedbackError("评分必须是 1~5 的整数")
    tags = tags or []
    bad_tags = [t for t in tags if t not in TAGS]
    if bad_tags:
        raise FeedbackError("未知标签: %s" % "、".join(bad_tags))
    if len(comment) > 500:
        raise FeedbackError("评价内容过长（最多 500 字）")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        if order_id is not None:
            exists = conn.execute("SELECT 1 FROM feedback WHERE order_id=?",
                                  (order_id,)).fetchone()
            if exists:
                raise FeedbackError("该订单已评价")
        cur = conn.execute(
            "INSERT INTO feedback(order_id,store_id,sku,member_id,rating,tags,"
            "comment,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (order_id, store_id, sku, member_id, rating, ",".join(tags),
             comment, now()))
        conn.commit()
        return get(cur.lastrowid, conn)
    finally:
        if own:
            conn.close()


def get(fid, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM feedback WHERE feedback_id=?",
                           (fid,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def summary(store_id=None, days=30, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        since = time.strftime("%Y-%m-%d %H:%M:%S",
                              time.localtime(time.time() - days * 86400))
        sql = ("SELECT COUNT(*) n, AVG(rating) avg_rating, SUM(rating>=4) good,"
               " SUM(rating<=2) bad FROM feedback WHERE created_at>=?")
        args = [since]
        if store_id:
            sql += " AND store_id=?"
            args.append(store_id)
        row = conn.execute(sql, args).fetchone()
        n = row["n"] or 0
        tag_rows = conn.execute(
            "SELECT tags FROM feedback WHERE created_at>=?" +
            (" AND store_id=?" if store_id else ""), args).fetchall()
        counter = {}
        for r in tag_rows:
            for t in (r["tags"] or "").split(","):
                if t:
                    counter[t] = counter.get(t, 0) + 1
        return {
            "store_id": store_id, "days": days, "count": n,
            "avg_rating": round(row["avg_rating"], 2) if row["avg_rating"] else None,
            "good_rate": round((row["good"] or 0) / n, 3) if n else None,
            "bad_rate": round((row["bad"] or 0) / n, 3) if n else None,
            "top_tags": sorted(counter.items(), key=lambda x: -x[1])[:8],
        }
    finally:
        if own:
            conn.close()


def recent(limit=20, store_id=None, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        sql = "SELECT * FROM feedback"
        args = []
        if store_id:
            sql += " WHERE store_id=?"
            args.append(store_id)
        sql += " ORDER BY feedback_id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        if own:
            conn.close()
