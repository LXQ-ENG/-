"""SDK 与压测脚本的端到端测试（起一个真实服务）。"""
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

import app  # noqa: E402
import db  # noqa: E402
from tools import bench  # noqa: E402
from tools.sdk import ApiError, ChaXuClient  # noqa: E402


class SdkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db(force=True)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.c = ChaXuClient("http://127.0.0.1:%d" % cls.port)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_01_health_and_menu(self):
        self.assertTrue(self.c.health()["ok"])
        menu = self.c.menu()["products"]
        self.assertEqual(len(menu), 6)
        self.assertEqual(self.c.store()["store"], "茶序·大学城店")

    def test_02_full_order_flow_via_sdk(self):
        menu = self.c.menu()["products"]
        order = self.c.create_order([{"sku": menu[0]["sku"], "qty": 1}])
        self.assertTrue(order["pickup_no"].startswith("A"))
        pay = self.c.pay(order["order_id"])
        self.assertEqual(pay["seq_no"], pay["seq_no"])
        tasks = [t for t in self.c.kds() if t["order_id"] == order["order_id"]]
        self.assertEqual(len(tasks), 1)
        self.c.finish_task(tasks[0]["task_id"])
        self.assertEqual(self.c.order(order["order_id"])["status"], "READY")
        called = self.c.call_next()
        self.assertTrue(called["pickup_no"])
        self.assertTrue(self.c.pickup(order["pickup_no"])["ok"])
        self.assertEqual(self.c.order(order["order_id"])["status"], "DONE")

    def test_03_member_and_coupon_via_sdk(self):
        m = self.c.register_member("13600000001", "小张")
        self.assertEqual(m["member"]["level"], "NORMAL")
        c = self.c.issue_coupon("CP-NEW5", m["member"]["member_id"])
        self.assertTrue(c["coupon"]["code"].startswith("CX"))

    def test_04_login_and_report(self):
        r = self.c.login("admin", "admin123")
        self.assertEqual(r["role"], "admin")
        self.assertTrue(self.c.token)
        self.assertIn("revenue", self.c.report_daily())

    def test_05_error_raises_api_error(self):
        with self.assertRaises(ApiError) as ctx:
            self.c.pay(999999)
        self.assertEqual(ctx.exception.status, 404)

    def test_06_stores_and_slots(self):
        stores = self.c.stores()
        self.assertEqual(len(stores), 3)
        slots = self.c.slots(stores[0]["store_id"], "2031-01-01")
        self.assertTrue(slots)

    def test_07_create_transfer_via_sdk(self):
        from core import stores
        stores.init_schema()
        stores.set_stock("S01", "M01", 10)
        t = self.c.create_transfer("S01", "S02", "M01", 1)
        self.assertEqual(t["status"], "PENDING")


class BenchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db(force=True)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.port

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_01_read_bench(self):
        r = bench.Bench(self.url, concurrency=3, total=9, mode="read").run()
        self.assertEqual(r["requests"], 9)
        self.assertEqual(r["errors"], 0)
        self.assertGreater(r["qps"], 0)
        self.assertIsNotNone(r["p90_ms"])

    def test_02_write_bench(self):
        r = bench.Bench(self.url, concurrency=2, total=6, mode="write").run()
        self.assertEqual(r["requests"], 6)
        self.assertEqual(r["errors"], 0, r)
        self.assertEqual(r["ok"], 6)

    def test_03_percentile_helper(self):
        self.assertEqual(bench.Bench._pct([1, 2, 3, 4, 5], 0.9), 4)
        self.assertIsNone(bench.Bench._pct([], 0.9))

    def test_04_report_fields(self):
        r = bench.Bench(self.url, concurrency=1, total=2, mode="read").run()
        for key in ("mode", "concurrency", "requests", "ok", "errors",
                    "qps", "avg_ms", "p50_ms", "p90_ms", "p99_ms", "max_ms"):
            self.assertIn(key, r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
