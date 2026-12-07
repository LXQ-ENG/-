"""下单与会员/优惠券联动、并发下单测试。"""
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


class OrderCouponTest(unittest.TestCase):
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

    def test_01_order_without_coupon(self):
        code, j = self.call("POST", "/api/orders", {"items": [{"sku": "MT001", "qty": 1}]})
        self.assertEqual(code, 200)
        self.assertEqual(j["amount"], 16.0)
        self.assertEqual(j["discount"], 0.0)

    def test_02_order_with_member_and_coupon(self):
        code, m = self.call("POST", "/api/members", {"phone": "13700000001"})
        mid = m["member"]["member_id"]
        code, c = self.call("POST", "/api/coupons/issue",
                            {"template_id": "CP-NEW5", "member_id": mid})
        coupon = c["coupon"]["code"]
        code, j = self.call("POST", "/api/orders", {
            "items": [{"sku": "MT001", "qty": 2}],
            "member_id": mid, "coupon_code": coupon})
        self.assertEqual(code, 200, j)
        self.assertEqual(j["discount"], 5.0)
        self.assertEqual(j["amount"], 27.0)      # 32 - 5

        # 支付后：券被核销、会员积分增加
        code, p = self.call("POST", "/api/orders/%d/pay" % j["order_id"])
        self.assertEqual(code, 200)
        code, lst = self.call("GET", "/api/members/13700000001/coupons")
        self.assertTrue(all(x["status"] == "USED" for x in lst["coupons"]))
        code, mm = self.call("GET", "/api/members/13700000001")
        self.assertGreater(mm["member"]["points"], 0)
        self.assertAlmostEqual(mm["member"]["total_spent"], 27.0, places=2)

    def test_03_coupon_not_meet_min(self):
        code, c = self.call("POST", "/api/coupons/issue", {"template_id": "CP-FULL20"})
        coupon = c["coupon"]["code"]
        code, j = self.call("POST", "/api/orders", {
            "items": [{"sku": "FT002", "qty": 1}],     # 13 元 < 20
            "coupon_code": coupon})
        self.assertEqual(code, 400)
        self.assertIn("最低消费", j["error"])

    def test_04_used_coupon_rejected(self):
        code, m = self.call("POST", "/api/members", {"phone": "13700000002"})
        mid = m["member"]["member_id"]
        code, c = self.call("POST", "/api/coupons/issue", {"template_id": "CP-NEW5"})
        coupon = c["coupon"]["code"]
        code, j = self.call("POST", "/api/orders", {
            "items": [{"sku": "MT002", "qty": 1}], "member_id": mid,
            "coupon_code": coupon})
        self.call("POST", "/api/orders/%d/pay" % j["order_id"])
        code, j2 = self.call("POST", "/api/orders", {
            "items": [{"sku": "MT002", "qty": 1}], "member_id": mid,
            "coupon_code": coupon})
        self.assertEqual(code, 400)
        self.assertIn("已使用", j2["error"])


class ConcurrencyTest(unittest.TestCase):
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
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())

    def test_01_parallel_orders_unique_pickup(self):
        results, errors = [], []

        def worker(i):
            try:
                j = self.call("POST", "/api/orders",
                              {"items": [{"sku": "FT001", "qty": 1}]})
                results.append(j["pickup_no"])
            except Exception as exc:
                errors.append(repr(exc))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 20)
        self.assertEqual(len(set(results)), 20, "取餐号出现重复")

    def test_02_parallel_pay_only_one_wins(self):
        j = self.call("POST", "/api/orders", {"items": [{"sku": "FT002", "qty": 1}]})
        oid = j["order_id"]
        ok, fail = [], []

        def worker():
            try:
                self.call("POST", "/api/orders/%d/pay" % oid)
                ok.append(1)
            except Exception:
                fail.append(1)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(ok), 1, "同一订单被重复支付")
        self.assertEqual(len(fail), 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
