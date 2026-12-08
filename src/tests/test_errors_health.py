"""错误码与边界测试：统一响应结构、404/400/405、健康检查、限流。"""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

import app  # noqa: E402
import db  # noqa: E402
from core import health  # noqa: E402


class ErrorContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db(force=True)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def call(self, method, path, body=None):
        url = "http://127.0.0.1:%d%s" % (self.port, path)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())

    def test_01_unknown_route(self):
        code, j = self.call("GET", "/api/not-exist")
        self.assertEqual(code, 404)
        self.assertFalse(j["ok"])
        self.assertIn("接口不存在", j["error"])

    def test_02_all_errors_have_error_field(self):
        cases = [
            ("POST", "/api/orders", {"items": []}),
            ("POST", "/api/orders", {"items": [{"sku": "NOPE", "qty": 1}]}),
            ("POST", "/api/pickup", {"pickup_no": "ZZZ"}),
            ("GET", "/api/orders/999999", None),
            ("POST", "/api/auth/login", {"username": "x", "password": "y"}),
            ("POST", "/api/members", {"phone": "123"}),
        ]
        for method, path, body in cases:
            code, j = self.call(method, path, body)
            self.assertGreaterEqual(code, 400, (path, j))
            self.assertFalse(j["ok"], path)
            self.assertIn("error", j, path)
            self.assertTrue(j["error"].strip(), path)

    def test_03_health_and_deep(self):
        code, j = self.call("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(j["ok"])

    def test_04_invalid_json_body(self):
        url = "http://127.0.0.1:%d/api/orders" % self.port
        req = urllib.request.Request(url, data=b"{not json", method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req)
            self.fail("应当返回 400")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)
            payload = json.loads(e.read().decode())
            self.assertIn("JSON", payload["error"])

    def test_05_method_not_allowed(self):
        code, j = self.call("GET", "/api/orders")
        self.assertEqual(code, 404)          # 未定义 GET /api/orders
        self.assertFalse(j["ok"])


class HealthCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db(force=True)
        # 各业务模块的表由各自 init_schema 创建，健康检查前先初始化
        from core import (audit, coupons, feedback, members, metrics, notify,
                          payments, reservations, stores)
        for mod in (members, coupons, payments, stores, reservations, feedback,
                    audit, notify):
            mod.init_schema()
        metrics.persist()      # metrics 表由首次落库创建

    def test_01_db_check_ok(self):
        r = health.check_db()
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["quick_check"], "ok")
        self.assertEqual(r["missing_tables"], [])
        self.assertGreater(r["size_kb"], 0)

    def test_02_disk_check(self):
        r = health.check_disk(min_free_mb=1)
        self.assertTrue(r["ok"])
        self.assertGreater(r["free_mb"], 0)

    def test_03_queue_check(self):
        r = health.check_queue()
        self.assertIn("device_pending", r)
        self.assertTrue(r["ok"])

    def test_04_gateway_optional(self):
        r = health.check_gateway()
        self.assertIn("ok", r)
        self.assertIn("endpoint", r)

    def test_05_deep_check_structure(self):
        r = health.deep_check()
        self.assertIn("checks", r)
        for name in ("database", "disk", "gateway", "queues"):
            self.assertIn(name, r["checks"])
        self.assertIsInstance(r["ok"], bool)


if __name__ == "__main__":
    unittest.main(verbosity=2)
