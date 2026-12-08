"""运维类模块测试：限流、指标、评价、调度器。"""
import os
import sys
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

from core import feedback, metrics, ratelimit  # noqa: E402
from jobs import scheduler  # noqa: E402


class RateLimitTest(unittest.TestCase):
    def test_01_allow_until_capacity(self):
        lim = ratelimit.Limiter(capacity=3, per_minute=60)
        self.assertTrue(lim.allow("k"))
        self.assertTrue(lim.allow("k"))
        self.assertTrue(lim.allow("k"))
        self.assertFalse(lim.allow("k"))

    def test_02_independent_keys(self):
        lim = ratelimit.Limiter(capacity=1, per_minute=60)
        self.assertTrue(lim.allow("a"))
        self.assertFalse(lim.allow("a"))
        self.assertTrue(lim.allow("b"))

    def test_03_retry_after_positive(self):
        lim = ratelimit.Limiter(capacity=1, per_minute=60)
        lim.allow("x")
        self.assertGreater(lim.retry_after("x"), 0)

    def test_04_snapshot_and_reset(self):
        lim = ratelimit.Limiter(capacity=2, per_minute=60)
        lim.allow("y")
        lim.allow("y")
        lim.allow("y")
        snap = lim.snapshot()
        self.assertEqual(snap["rejected"]["y"], 1)
        lim.reset("y")
        self.assertEqual(lim.snapshot()["rejected"], {})

    def test_05_check_helper(self):
        ok, retry = ratelimit.check("read", "ip:test")
        self.assertTrue(ok)
        self.assertEqual(retry, 0.0)


class MetricsTest(unittest.TestCase):
    def setUp(self):
        metrics.metrics.reset()

    def test_01_record_and_snapshot(self):
        m = metrics.metrics
        m.record("/api/a", 200, 10)
        m.record("/api/a", 200, 30)
        m.record("/api/a", 500, 50)
        snap = m.snapshot()
        self.assertEqual(snap["total_requests"], 3)
        self.assertEqual(snap["error_total"], 1)
        self.assertAlmostEqual(snap["error_rate"], 1 / 3, places=3)
        self.assertEqual(snap["by_path"]["/api/a"]["count"], 3)
        self.assertEqual(snap["by_path"]["/api/a"]["errors"], 1)
        self.assertGreaterEqual(snap["by_path"]["/api/a"]["p90_ms"], 30)

    def test_02_percentile(self):
        m = metrics.metrics
        for v in (5, 10, 20, 40, 100):
            m.record("/x", 200, v)
        self.assertEqual(m.snapshot()["by_path"]["/x"]["p90_ms"], 100)

    def test_03_reset(self):
        metrics.metrics.record("/a", 200, 1)
        metrics.metrics.reset()
        self.assertEqual(metrics.metrics.snapshot()["total_requests"], 0)

    def test_04_persist_and_history(self):
        metrics.metrics.record("/persist", 200, 5)
        metrics.persist()
        rows = metrics.history(5)
        self.assertTrue(rows)
        self.assertIn("total_requests", rows[0]["snapshot"])


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        feedback.init_schema()
        conn = feedback.connect()
        conn.execute("DELETE FROM feedback")
        conn.commit()
        conn.close()

    def test_01_create_valid(self):
        f = feedback.create(5, order_id=101, store_id="S01", sku="MT001",
                            tags=["口味好", "出餐快"], comment="很好喝")
        self.assertEqual(f["rating"], 5)
        self.assertIn("口味好", f["tags"])

    def test_02_rating_range(self):
        for bad in (0, 6, -1):
            with self.assertRaises(feedback.FeedbackError):
                feedback.create(bad)
        with self.assertRaises(feedback.FeedbackError):
            feedback.create("5")

    def test_03_unknown_tag(self):
        with self.assertRaises(feedback.FeedbackError):
            feedback.create(4, tags=["不存在的标签"])

    def test_04_duplicate_order(self):
        feedback.create(5, order_id=202)
        with self.assertRaises(feedback.FeedbackError):
            feedback.create(4, order_id=202)

    def test_05_comment_too_long(self):
        with self.assertRaises(feedback.FeedbackError):
            feedback.create(3, comment="x" * 501)

    def test_06_summary(self):
        feedback.create(5, store_id="S01", tags=["口味好"])
        feedback.create(5, store_id="S01", tags=["口味好", "服务好"])
        feedback.create(1, store_id="S01", tags=["太慢"])
        s = feedback.summary(store_id="S01", days=1)
        self.assertEqual(s["count"], 3)
        self.assertAlmostEqual(s["avg_rating"], 3.67, places=2)
        self.assertAlmostEqual(s["good_rate"], 0.667, places=3)
        self.assertEqual(s["top_tags"][0][0], "口味好")

    def test_07_recent(self):
        feedback.create(4, store_id="S02")
        rows = feedback.recent(limit=5, store_id="S02")
        self.assertEqual(len(rows), 1)


class SchedulerTest(unittest.TestCase):
    def test_01_tick_respects_interval(self):
        calls = []

        def job():
            calls.append(time.time())
            return {"ok": True}

        sched = scheduler.Scheduler(jobs=[("t", 100, job)])
        self.assertEqual(sched.tick(now_ts=1000), ["t"])
        self.assertEqual(sched.tick(now_ts=1050), [])       # 未到间隔
        self.assertEqual(sched.tick(now_ts=1101), ["t"])    # 到间隔
        self.assertEqual(len(calls), 2)

    def test_02_failure_recorded(self):
        def boom():
            raise RuntimeError("炸了")

        sched = scheduler.Scheduler(jobs=[("bad", 0, boom)])
        sched.tick(now_ts=1)
        r = sched.results[-1]
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("炸了", r["result"]["error"])

    def test_03_elapsed_measured(self):
        sched = scheduler.Scheduler(jobs=[("fast", 0, lambda: {"n": 1})])
        sched.tick(now_ts=2)
        self.assertGreaterEqual(sched.results[-1]["elapsed_ms"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
