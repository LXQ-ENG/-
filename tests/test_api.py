"""端到端接口测试：python -m unittest discover -s tests -v"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import db  # noqa: E402


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.tmp = base
        db.DB_PATH = os.path.join(base, "test_chaxu.db")
        db.init_db(force=True)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    # ---------------------------------------------------------------- 工具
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

    # ---------------------------------------------------------------- 用例
    def test_01_health_and_menu(self):
        code, j = self.call("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(j["ok"])
        code, j = self.call("GET", "/api/menu")
        self.assertEqual(len(j["products"]), 6)
        self.assertTrue(all(p["available"] for p in j["products"]))

    def test_02_full_flow(self):
        # 1. 下单
        code, j = self.call("POST", "/api/orders", {"items": [
            {"sku": "MT001", "qty": 2, "sugar": "半糖", "ice": "少冰"}]})
        self.assertEqual(code, 200, j)
        oid = j["order_id"]
        self.assertEqual(j["amount"], 32.0)
        self.assertTrue(j["pickup_no"].startswith("A"))

        # 2. 支付
        code, j = self.call("POST", "/api/orders/%d/pay" % oid)
        self.assertEqual(code, 200, j)
        seq = j["seq_no"]

        # 3. 订单状态
        code, j = self.call("GET", "/api/orders/%d" % oid)
        self.assertEqual(j["order"]["status"], "MAKING")

        # 4. 后厨：开始 + 完成
        code, kds = self.call("GET", "/api/kds")
        task = [t for t in kds["tasks"] if t["order_id"] == oid][0]
        self.assertEqual(task["seq_no"], seq)
        self.assertEqual(task["status"], "QUEUED")
        self.assertEqual(self.call("POST", "/api/kds/%d/start" % task["task_id"])[0], 200)
        self.assertEqual(self.call("POST", "/api/kds/%d/finish" % task["task_id"])[0], 200)

        # 5. 原料扣减：MT001 每杯 0.35L 红茶底，2 杯 → 120 - 0.7
        code, mats = self.call("GET", "/api/admin/materials")
        tea = [m for m in mats["materials"] if m["material_id"] == "M01"][0]
        self.assertAlmostEqual(tea["stock_qty"], 120.0 - 0.7, places=3)

        # 6. 订单变为待取餐
        code, j = self.call("GET", "/api/orders/%d" % oid)
        self.assertEqual(j["order"]["status"], "READY")

        # 7. 叫号 + 取餐
        code, j = self.call("POST", "/api/call")
        self.assertEqual(code, 200, j)
        pickup_no = j["pickup_no"]
        code, j = self.call("POST", "/api/pickup", {"pickup_no": pickup_no})
        self.assertEqual(code, 200, j)
        code, j = self.call("GET", "/api/orders/%d" % oid)
        self.assertEqual(j["order"]["status"], "DONE")

        # 8. 看板统计
        code, s = self.call("GET", "/api/admin/summary")
        self.assertGreaterEqual(s["revenue"], 32.0)
        self.assertGreaterEqual(s["cups"], 2)

    def test_03_invalid_pay_twice(self):
        code, j = self.call("POST", "/api/orders", {"items": [{"sku": "FT001", "qty": 1}]})
        oid = j["order_id"]
        self.assertEqual(self.call("POST", "/api/orders/%d/pay" % oid)[0], 200)
        code, j = self.call("POST", "/api/orders/%d/pay" % oid)
        self.assertEqual(code, 400)
        self.assertIn("不能支付", j["error"])

    def test_04_empty_cart(self):
        code, j = self.call("POST", "/api/orders", {"items": []})
        self.assertEqual(code, 400)
        self.assertIn("购物车为空", j["error"])

    def test_05_unknown_pickup(self):
        code, j = self.call("POST", "/api/pickup", {"pickup_no": "Z999"})
        self.assertEqual(code, 404)

    def test_06_priority(self):
        code, j = self.call("POST", "/api/orders", {"items": [{"sku": "MT003", "qty": 1}]})
        oid = j["order_id"]
        self.call("POST", "/api/orders/%d/pay" % oid)
        code, kds = self.call("GET", "/api/kds")
        task = [t for t in kds["tasks"] if t["order_id"] == oid][0]
        self.assertEqual(self.call("POST", "/api/kds/%d/priority" % task["task_id"])[0], 200)
        code, kds = self.call("GET", "/api/kds")
        task = [t for t in kds["tasks"] if t["order_id"] == oid][0]
        self.assertEqual(task["priority"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
