"""深度健康检查：数据库、关键表、设备网关、磁盘空间、后台任务。

与 /api/health（存活探针）不同，这里做"就绪探针"：
    python -m core.health            # 人工检查，退出码 0/1
    GET /api/health/deep             # 供监控系统调用
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import time

REQUIRED_TABLES = [
    "products", "materials", "orders", "order_items", "tasks", "calls",
    "members", "coupons", "payments", "stores", "store_stock",
    "reservation_slots", "feedback", "audit_log",
]

OPTIONAL_TABLES = ["device_outbox", "edge_mutations", "notify_queue",
                   "report_daily", "metrics_snapshot"]


def db_path():
    return os.environ.get("CHAXU_DB", os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chaxu.db"))


def check_db():
    path = db_path()
    if not os.path.exists(path):
        return {"ok": False, "error": "数据库文件不存在", "path": path}
    try:
        conn = sqlite3.connect(path, timeout=3)
        try:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            missing = [t for t in REQUIRED_TABLES if t not in tables]
            quick = conn.execute("PRAGMA quick_check").fetchone()[0]
            size = os.path.getsize(path)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {"ok": False, "error": "数据库无法打开: %s" % exc}
    return {"ok": not missing and quick == "ok",
            "path": path, "size_kb": round(size / 1024, 1),
            "quick_check": quick, "missing_tables": missing,
            "optional_present": [t for t in OPTIONAL_TABLES if t in tables]}


def check_disk(min_free_mb=200):
    path = os.path.dirname(db_path())
    usage = shutil.disk_usage(path or ".")
    free_mb = round(usage.free / 1024 / 1024, 1)
    return {"ok": free_mb >= min_free_mb, "free_mb": free_mb,
            "min_free_mb": min_free_mb,
            "total_gb": round(usage.total / 1024 ** 3, 1)}


def check_gateway():
    """设备网关是否在跑：尝试连接 9100 端口。"""
    import socket
    host, port = "127.0.0.1", int(os.environ.get("CHAXU_GATEWAY_PORT", "9100"))
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return {"ok": True, "endpoint": "%s:%d" % (host, port)}
    except OSError as exc:
        return {"ok": False, "endpoint": "%s:%d" % (host, port),
                "error": "网关不可达（不影响主流程）", "detail": str(exc)}


def check_queue():
    """发件箱/通知队列积压。"""
    path = db_path()
    if not os.path.exists(path):
        return {"ok": False, "error": "数据库不存在"}
    conn = sqlite3.connect(path, timeout=3)
    try:
        result = {}

        def count(table, where):
            try:
                return conn.execute("SELECT COUNT(*) FROM %s WHERE %s"
                                    % (table, where)).fetchone()[0]
            except sqlite3.Error:
                return None

        result["device_pending"] = count("device_outbox", "status='PENDING'")
        result["notify_pending"] = count("notify_queue", "status='PENDING'")
        result["notify_failed"] = count("notify_queue", "status='FAILED'")
        result["edge_pending"] = count("edge_mutations", "status='PENDING'")
        result["edge_conflicts"] = count("edge_conflicts",
                                         "resolution='UNRESOLVED'")
        ok = all((v or 0) < 500 for v in result.values() if v is not None)
        return {"ok": ok, **result}
    finally:
        conn.close()


def deep_check():
    started = time.time()
    checks = {
        "database": check_db(),
        "disk": check_disk(),
        "gateway": check_gateway(),
        "queues": check_queue(),
    }
    # 网关不可用不判定整体失败（主流程不依赖）
    hard = [k for k in ("database", "disk", "queues") if not checks[k]["ok"]]
    return {
        "ok": not hard,
        "failed": hard,
        "elapsed_ms": round((time.time() - started) * 1000, 1),
        "checks": checks,
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    import json
    result = deep_check()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
