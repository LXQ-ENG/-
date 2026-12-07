"""轻量压测：并发下单/查询，统计 QPS、P50/P90/P99、错误率。

用法：
    python tools/bench.py --url http://127.0.0.1:8000 --concurrency 10 --requests 200
    python tools/bench.py --url ... --mode read
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request


class Bench:
    def __init__(self, base, concurrency=10, total=100, mode="write"):
        self.base = base.rstrip("/")
        self.concurrency = concurrency
        self.total = total
        self.mode = mode
        self.latencies = []
        self.errors = []
        self._lock = threading.Lock()
        self._issued = 0

    def _next(self):
        with self._lock:
            if self._issued >= self.total:
                return False
            self._issued += 1
            return True

    def _call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())

    def one_write(self):
        j = self._call("POST", "/api/orders", {
            "items": [{"sku": "MT001", "qty": 1}]})
        self._call("POST", "/api/orders/%d/pay" % j["order_id"])

    def one_read(self):
        self._call("GET", "/api/menu")

    def worker(self):
        while self._next():
            started = time.perf_counter()
            try:
                if self.mode == "write":
                    self.one_write()
                else:
                    self.one_read()
                ok = True
            except Exception as exc:
                ok = False
                with self._lock:
                    self.errors.append(repr(exc))
            elapsed = (time.perf_counter() - started) * 1000
            with self._lock:
                if ok:
                    self.latencies.append(elapsed)

    def run(self):
        threads = [threading.Thread(target=self.worker) for _ in range(self.concurrency)]
        started = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        wall = time.perf_counter() - started
        return self.report(wall)

    @staticmethod
    def _pct(values, p):
        if not values:
            return None
        data = sorted(values)
        idx = max(0, min(len(data) - 1, int(len(data) * p) - 1))
        return round(data[idx], 2)

    def report(self, wall):
        lat = self.latencies
        return {
            "mode": self.mode,
            "concurrency": self.concurrency,
            "requests": self.total,
            "ok": len(lat),
            "errors": len(self.errors),
            "error_rate": round(len(self.errors) / self.total, 4) if self.total else 0,
            "wall_seconds": round(wall, 2),
            "qps": round(self.total / wall, 2) if wall else None,
            "avg_ms": round(statistics.mean(lat), 2) if lat else None,
            "p50_ms": self._pct(lat, 0.50),
            "p90_ms": self._pct(lat, 0.90),
            "p99_ms": self._pct(lat, 0.99),
            "max_ms": round(max(lat), 2) if lat else None,
        }


def main(argv=None):
    ap = argparse.ArgumentParser(description="茶序压测脚本")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--concurrency", type=int, default=10)
    ap.add_argument("--requests", type=int, default=100)
    ap.add_argument("--mode", choices=["write", "read"], default="write")
    args = ap.parse_args(argv)
    result = Bench(args.url, args.concurrency, args.requests, args.mode).run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
