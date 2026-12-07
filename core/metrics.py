"""运行时指标：请求计数、耗时分布、错误率，供 /api/metrics 与运维台展示。

不引入 Prometheus 依赖，用内存计数 + 简单分位统计，进程重启即清零；
需要持久化时由 jobs 定时把快照写入 metrics_snapshot 表。
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections import defaultdict

SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics_snapshot (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    payload    TEXT NOT NULL
);
"""


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self.started_at = time.time()
        self.counters = defaultdict(int)          # path -> 次数
        self.errors = defaultdict(int)            # path -> 5xx 次数
        self.status = defaultdict(int)            # "200" -> 次数
        self.durations = defaultdict(list)        # path -> [ms, ...]
        self.max_samples = 500

    def record(self, path, status, duration_ms):
        with self._lock:
            self.counters[path] += 1
            self.status[str(status)] += 1
            if status >= 500:
                self.errors[path] += 1
            bucket = self.durations[path]
            bucket.append(float(duration_ms))
            if len(bucket) > self.max_samples:
                del bucket[: len(bucket) - self.max_samples]

    @staticmethod
    def _pct(values, p):
        if not values:
            return None
        data = sorted(values)
        import math
        idx = max(0, min(len(data) - 1, int(math.ceil(len(data) * p)) - 1))
        return round(data[idx], 2)

    def snapshot(self):
        with self._lock:
            total = sum(self.counters.values())
            err = sum(self.errors.values())
            per_path = {}
            for path, n in self.counters.items():
                ds = self.durations.get(path, [])
                per_path[path] = {
                    "count": n,
                    "errors": self.errors.get(path, 0),
                    "avg_ms": round(sum(ds) / len(ds), 2) if ds else None,
                    "p90_ms": self._pct(ds, 0.9),
                    "max_ms": round(max(ds), 2) if ds else None,
                }
            return {
                "uptime_seconds": int(time.time() - self.started_at),
                "total_requests": total,
                "error_total": err,
                "error_rate": round(err / total, 4) if total else 0.0,
                "by_status": dict(self.status),
                "by_path": per_path,
            }

    def reset(self):
        with self._lock:
            self.counters.clear()
            self.errors.clear()
            self.status.clear()
            self.durations.clear()


metrics = Metrics()


def db_path():
    return os.environ.get("CHAXU_DB", os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chaxu.db"))


def persist(snapshot=None):
    """把当前快照写入数据库，供重启后追溯。"""
    import json
    snap = snapshot or metrics.snapshot()
    conn = sqlite3.connect(db_path(), timeout=5)
    try:
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO metrics_snapshot(created_at,payload) VALUES(?,?)",
                     (time.strftime("%Y-%m-%d %H:%M:%S"),
                      json.dumps(snap, ensure_ascii=False)))
        conn.commit()
        return snap
    finally:
        conn.close()


def history(limit=20):
    import json
    conn = sqlite3.connect(db_path(), timeout=5)
    try:
        conn.executescript(SCHEMA)
        rows = conn.execute("SELECT created_at,payload FROM metrics_snapshot "
                            "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{"at": r[0], "snapshot": json.loads(r[1])} for r in rows]
    finally:
        conn.close()
