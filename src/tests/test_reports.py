"""报表 ETL 测试：日结、时段分布、商品结构、分位数、CSV 导出。"""
import csv
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

import db  # noqa: E402
from reports import etl  # noqa: E402

DATE = "2026-12-02"


class EtlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db(force=True)
        etl.init_schema()
        conn = db.connect()
        # 构造 4 张订单：3 张已完成（等待 5/12/20 分钟），1 张待支付（不计入）
        rows = [
            ("MAKING", 32.0, DATE + " 10:05:00", DATE + " 10:05:00", None, 2),
            ("DONE", 21.0, DATE + " 11:00:00", DATE + " 11:00:00",
             DATE + " 11:05:00", 1),
            ("DONE", 19.0, DATE + " 14:00:00", DATE + " 14:00:00",
             DATE + " 14:12:00", 1),
            ("DONE", 16.0, DATE + " 20:00:00", DATE + " 20:00:00",
             DATE + " 20:20:00", 1),
            ("PENDING", 99.0, DATE + " 21:00:00", None, None, 3),
        ]
        for status, amount, created, paid, done, qty in rows:
            cur = conn.execute(
                "INSERT INTO orders(pickup_no,channel,status,amount,created_at,"
                "paid_at,done_at) VALUES(?,?,?,?,?,?,?)",
                ("A%03d" % qty, "miniapp", status, amount, created, paid, done))
            oid = cur.lastrowid
            conn.execute("INSERT INTO order_items(order_id,sku,qty,sugar,ice,"
                         "toppings) VALUES(?,?,?,?,?,?)",
                         (oid, "MT001", qty, "半糖", "少冰", ""))
        conn.commit()
        conn.close()

    def test_01_daily(self):
        r = etl.build_daily(DATE)
        self.assertEqual(r["orders"], 4)                  # 4 张已支付（含 MAKING）
        self.assertAlmostEqual(r["revenue"], 32 + 21 + 19 + 16, places=2)
        self.assertEqual(r["cups"], 2 + 1 + 1 + 1)
        self.assertEqual(r["late_orders"], 1)             # 20 分钟 > 15

    def test_02_percentile(self):
        self.assertEqual(etl.percentile([5, 12, 20], 0.9), 20)
        self.assertEqual(etl.percentile([10], 0.9), 10)
        self.assertIsNone(etl.percentile([], 0.9))

    def test_03_hourly(self):
        rows = etl.build_hourly(DATE)
        hours = {r["hour"]: r for r in rows}
        self.assertIn(11, hours)
        self.assertEqual(hours[11]["orders"], 1)
        self.assertNotIn(21, hours)                       # 待支付不计入

    def test_04_product(self):
        rows = etl.build_product(DATE)
        self.assertEqual(rows[0]["sku"], "MT001")
        self.assertEqual(rows[0]["qty"], 5)

    def test_05_export_csv(self):
        etl.run(DATE)
        paths = etl.export_csv(DATE)
        self.assertTrue(os.path.exists(paths["daily_csv"]))
        with open(paths["daily_csv"], encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0][0], "business_date")
        self.assertEqual(len(rows), 2)

    def test_06_idempotent(self):
        a = etl.build_daily(DATE)
        b = etl.build_daily(DATE)
        self.assertEqual(a["revenue"], b["revenue"])
        conn = etl.connect()
        try:
            n = conn.execute("SELECT COUNT(*) c FROM report_daily WHERE "
                             "business_date=?", (DATE,)).fetchone()["c"]
        finally:
            conn.close()
        self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
