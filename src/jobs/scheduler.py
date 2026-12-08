"""定时任务调度器：过期券扫描、日结报表、库存预警、指标落库。

用法：
    python -m jobs.scheduler --once          # 跑一轮后退出（CI/测试用）
    python -m jobs.scheduler                 # 常驻，每 60 秒检查一次
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import traceback

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from core import coupons, feedback, metrics, notify, stores  # noqa: E402
from reports import etl  # noqa: E402


def job_expire_coupons():
    n = coupons.expire_scan()
    return {"expired": n}


def job_daily_report():
    today = time.strftime("%Y-%m-%d")
    r = etl.build_daily(today)
    return {"date": today, "revenue": r["revenue"], "orders": r["orders"]}


def job_low_stock():
    lows = stores.low_stock()
    for row in lows[:5]:
        try:
            notify.init_schema()
            notify.enqueue("LOW_STOCK", row["store_id"],
                           {"material": row["name"], "qty": round(row["qty"], 2)})
        except Exception:
            pass
    return {"low_stock": len(lows)}


def job_metrics():
    metrics.persist()
    return {"persisted": True}


def job_feedback_digest():
    s = feedback.summary(days=1)
    return {"count": s["count"], "avg_rating": s["avg_rating"]}


JOBS = [
    ("expire_coupons", 300, job_expire_coupons),
    ("daily_report", 600, job_daily_report),
    ("low_stock", 300, job_low_stock),
    ("metrics", 120, job_metrics),
    ("feedback_digest", 3600, job_feedback_digest),
]


class Scheduler:
    def __init__(self, jobs=None):
        self.jobs = jobs or JOBS
        self.last_run = {name: 0.0 for name, _i, _f in self.jobs}
        self.results = []

    def tick(self, now_ts=None):
        now_ts = now_ts if now_ts is not None else time.time()
        ran = []
        for name, interval, fn in self.jobs:
            if now_ts - self.last_run.get(name, 0) < interval:
                continue
            started = time.time()
            try:
                result = fn()
                status = "OK"
            except Exception as exc:
                result = {"error": repr(exc)}
                status = "FAIL"
                traceback.print_exc()
            self.last_run[name] = now_ts
            self.results.append({"job": name, "status": status,
                                 "elapsed_ms": round((time.time() - started) * 1000, 1),
                                 "result": result, "at": time.strftime("%H:%M:%S")})
            ran.append(name)
        return ran

    def run_forever(self, interval=60, stop_after=None):
        started = time.time()
        try:
            while True:
                self.tick()
                if stop_after and time.time() - started > stop_after:
                    break
                time.sleep(interval)
        except KeyboardInterrupt:
            print("调度器已停止")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    args = ap.parse_args(argv)
    sched = Scheduler()
    if args.once:
        ran = sched.tick()
        print("执行任务:", ran or "（无到期任务）")
        for r in sched.results:
            print(r)
        return 0
    print("调度器启动，任务：", [name for name, _i, _f in JOBS])
    sched.run_forever(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
