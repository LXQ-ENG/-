"""边缘同步：门店断网时把写操作排队，恢复后按版本号合并，并保留冲突记录。

场景
    门店平板写本地队列 → 云端恢复后按序提交 → 若云端数据版本更高，则不覆盖并记冲突；
    店长可在运维台看到冲突清单，选择"以本地为准"或"以云端为准"。

表结构
    edge_mutations(id, op, entity, entity_id, payload, base_version, status,
                   created_at, synced_at, error)
    edge_conflicts(id, entity, entity_id, local_payload, remote_payload,
                   local_version, remote_version, resolution, created_at)
"""
from __future__ import annotations

import json
import os
import sqlite3
import time

DB_ENV = "CHAXU_DB"


def db_path():
    return os.environ.get(
        DB_ENV, os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "chaxu.db"))


def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS edge_mutations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    op           TEXT NOT NULL,          -- create_order / finish_task / pickup ...
    entity       TEXT NOT NULL,          -- order / task / material
    entity_id    TEXT,
    payload      TEXT NOT NULL,
    base_version INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'PENDING',   -- PENDING/SYNCED/CONFLICT/FAILED
    created_at   TEXT NOT NULL,
    synced_at    TEXT,
    error        TEXT
);
CREATE TABLE IF NOT EXISTS edge_conflicts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    mutation_id    INTEGER NOT NULL,
    entity         TEXT NOT NULL,
    entity_id      TEXT,
    local_payload  TEXT NOT NULL,
    remote_payload TEXT NOT NULL,
    local_version  INTEGER NOT NULL,
    remote_version INTEGER NOT NULL,
    resolution     TEXT NOT NULL DEFAULT 'UNRESOLVED',
    created_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entity_versions (
    entity     TEXT NOT NULL,
    entity_id  TEXT NOT NULL,
    version    INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (entity, entity_id)
);
"""


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def init_schema():
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


# --------------------------------------------------------------------- 队列
def enqueue(op, entity, entity_id, payload, base_version=0):
    """离线时调用：把一次写操作放进本地队列。"""
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO edge_mutations(op,entity,entity_id,payload,"
            "base_version,created_at) VALUES(?,?,?,?,?,?)",
            (op, entity, str(entity_id), json.dumps(payload, ensure_ascii=False),
             int(base_version), now()))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def pending(limit=100):
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM edge_mutations WHERE status='PENDING' "
            "ORDER BY id LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def mark_synced(mid):
    conn = connect()
    try:
        conn.execute("UPDATE edge_mutations SET status='SYNCED', synced_at=? "
                     "WHERE id=?", (now(), mid))
        conn.commit()
    finally:
        conn.close()


def mark_failed(mid, error, retries_ok=True):
    conn = connect()
    try:
        conn.execute("UPDATE edge_mutations SET status=?, error=? WHERE id=?",
                     ("PENDING" if retries_ok else "FAILED", str(error)[:300], mid))
        conn.commit()
    finally:
        conn.close()


def version_of(entity, entity_id):
    conn = connect()
    try:
        row = conn.execute("SELECT version FROM entity_versions WHERE entity=? "
                           "AND entity_id=?", (entity, str(entity_id))).fetchone()
        return int(row["version"]) if row else 0
    finally:
        conn.close()


def bump_version(entity, entity_id):
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO entity_versions(entity,entity_id,version,updated_at)"
            " VALUES(?,?,1,?) ON CONFLICT(entity,entity_id) DO UPDATE SET "
            "version=version+1, updated_at=excluded.updated_at",
            (entity, str(entity_id), now()))
        conn.commit()
        return version_of(entity, entity_id)
    finally:
        conn.close()


# --------------------------------------------------------------------- 合并
def apply_mutation(m, handler=None):
    """尝试提交一条变更。返回 ('synced'|'conflict'|'skipped', 详情)。

    handler(op, entity, entity_id, payload, base_version) 由调用方注入，
    返回 (ok, remote_payload_or_error)。
    """
    remote_version = version_of(m["entity"], m["entity_id"])
    if remote_version > int(m["base_version"]):
        # 云端已被别人改过：不覆盖，登记冲突
        record_conflict(m, remote_version)
        return "conflict", remote_version
    if handler is None:
        mark_synced(m["id"])
        return "synced", None
    try:
        ok, data = handler(m["op"], m["entity"], m["entity_id"],
                           json.loads(m["payload"]), int(m["base_version"]))
    except Exception as exc:            # 网络/远端异常：保留重试
        mark_failed(m["id"], exc)
        return "failed", exc
    if ok:
        bump_version(m["entity"], m["entity_id"])
        mark_synced(m["id"])
        return "synced", data
    mark_failed(m["id"], data, retries_ok=False)
    return "failed", data


def record_conflict(m, remote_version):
    conn = connect()
    try:
        remote = conn.execute(
            "SELECT payload FROM edge_mutations WHERE entity=? AND entity_id=? "
            "AND status='SYNCED' ORDER BY id DESC LIMIT 1",
            (m["entity"], m["entity_id"])).fetchone()
        conn.execute(
            "INSERT INTO edge_conflicts(mutation_id,entity,entity_id,local_payload,"
            "remote_payload,local_version,remote_version,created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (m["id"], m["entity"], m["entity_id"], m["payload"],
             remote["payload"] if remote else "{}", int(m["base_version"]),
             int(remote_version), now()))
        conn.execute("UPDATE edge_mutations SET status='CONFLICT' WHERE id=?",
                     (m["id"],))
        conn.commit()
    finally:
        conn.close()


def drain(handler, limit=100):
    """离线恢复后调用：按序提交队列，返回统计。"""
    stats = {"synced": 0, "conflict": 0, "failed": 0}
    for m in pending(limit):
        result, _ = apply_mutation(m, handler)
        stats[result] = stats.get(result, 0) + 1
    return stats


def conflicts(unresolved_only=True):
    conn = connect()
    try:
        sql = "SELECT * FROM edge_conflicts"
        if unresolved_only:
            sql += " WHERE resolution='UNRESOLVED'"
        return [dict(r) for r in conn.execute(sql + " ORDER BY id").fetchall()]
    finally:
        conn.close()


def resolve_conflict(cid, resolution):
    """resolution: LOCAL(以本地为准) / REMOTE(以云端为准)"""
    if resolution not in ("LOCAL", "REMOTE"):
        raise ValueError("resolution 只能是 LOCAL 或 REMOTE")
    conn = connect()
    try:
        conn.execute("UPDATE edge_conflicts SET resolution=? WHERE id=?",
                     (resolution, cid))
        conn.commit()
    finally:
        conn.close()


def queue_depth():
    conn = connect()
    try:
        row = conn.execute("SELECT COUNT(*) c FROM edge_mutations WHERE "
                           "status='PENDING'").fetchone()
        return row["c"]
    finally:
        conn.close()
