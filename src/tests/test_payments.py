"""支付与对账测试：支付单、确认、重复回调、退款、渠道对账。"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

from core import payments  # noqa: E402


class PaymentTest(unittest.TestCase):
    def setUp(self):
        payments.init_schema()
        conn = payments.connect()
        for t in ("payments", "refunds", "channel_bills"):
            conn.execute("DELETE FROM %s" % t)
        conn.commit()
        conn.close()

    def test_01_create_and_confirm(self):
        p = payments.create(1001, 32.0, "WECHAT")
        self.assertEqual(p["status"], "INIT")
        p2 = payments.confirm(p["payment_id"], "TX-001")
        self.assertEqual(p2["status"], "SUCCESS")
        self.assertEqual(p2["txn_id"], "TX-001")
        self.assertIsNotNone(p2["paid_at"])

    def test_02_double_confirm_rejected(self):
        p = payments.create(1002, 21.0)
        payments.confirm(p["payment_id"], "TX-002")
        with self.assertRaises(payments.PayError):
            payments.confirm(p["payment_id"], "TX-002")

    def test_03_invalid_inputs(self):
        with self.assertRaises(payments.PayError):
            payments.create(1, 0)
        with self.assertRaises(payments.PayError):
            payments.create(1, 10, "BITCOIN")
        with self.assertRaises(payments.PayError):
            payments.confirm(999999)

    def test_04_partial_and_full_refund(self):
        p = payments.create(1003, 50.0)
        payments.confirm(p["payment_id"], "TX-003")
        p2 = payments.refund(p["payment_id"], 20.0, "少冰做成热饮", "manager")
        self.assertEqual(p2["status"], "PARTIAL_REFUNDED")
        self.assertEqual(p2["refunded"], 20.0)
        p3 = payments.refund(p["payment_id"], 30.0, "剩余退款", "manager")
        self.assertEqual(p3["status"], "REFUNDED")
        with self.assertRaises(payments.PayError):
            payments.refund(p["payment_id"], 1.0)
        self.assertEqual(len(payments.refunds_of(p["payment_id"])), 2)

    def test_05_refund_before_success(self):
        p = payments.create(1004, 10.0)
        with self.assertRaises(payments.PayError):
            payments.refund(p["payment_id"], 5.0)

    def test_06_fail_state(self):
        p = payments.create(1005, 15.0)
        p2 = payments.fail(p["payment_id"])
        self.assertEqual(p2["status"], "FAILED")
        with self.assertRaises(payments.PayError):
            payments.confirm(p["payment_id"])

    def test_07_bill_import_idempotent(self):
        rows = [{"txn_id": "TX-101", "amount": 32.0, "order_ref": "A001"},
                {"txn_id": "TX-102", "amount": 21.0, "order_ref": "A002"}]
        r1 = payments.import_bill("WECHAT", "2026-12-03", rows)
        r2 = payments.import_bill("WECHAT", "2026-12-03", rows)
        self.assertEqual(r1["imported"], 2)
        self.assertEqual(r2["imported"], 0)

    def test_08_reconcile_balanced(self):
        p = payments.create(2001, 32.0, "WECHAT")
        payments.confirm(p["payment_id"], "TX-201")
        conn = payments.connect()
        conn.execute("UPDATE payments SET paid_at='2026-12-04 10:00:00' "
                     "WHERE payment_id=?", (p["payment_id"],))
        conn.commit()
        conn.close()
        payments.import_bill("WECHAT", "2026-12-04",
                             [{"txn_id": "TX-201", "amount": 32.0}])
        r = payments.reconcile("WECHAT", "2026-12-04")
        self.assertTrue(r["balanced"], r)
        self.assertEqual(r["diff_total"], 0.0)

    def test_09_reconcile_diff(self):
        p = payments.create(2002, 19.0, "ALIPAY")
        payments.confirm(p["payment_id"], "TX-202")
        conn = payments.connect()
        conn.execute("UPDATE payments SET paid_at='2026-12-05 11:00:00' "
                     "WHERE payment_id=?", (p["payment_id"],))
        conn.commit()
        conn.close()
        payments.import_bill("ALIPAY", "2026-12-05",
                             [{"txn_id": "TX-202", "amount": 18.0},
                              {"txn_id": "TX-203", "amount": 5.0}])
        r = payments.reconcile("ALIPAY", "2026-12-05")
        self.assertFalse(r["balanced"])
        self.assertEqual(len(r["amount_mismatch"]), 1)
        self.assertEqual(len(r["missing_locally"]), 1)
        self.assertAlmostEqual(r["diff_total"], 4.0, places=2)

    def test_10_daily_summary(self):
        p1 = payments.create(3001, 16.0, "CASH")
        payments.confirm(p1["payment_id"], "TX-301")
        p2 = payments.create(3002, 20.0, "CASH")
        payments.confirm(p2["payment_id"], "TX-302")
        payments.refund(p2["payment_id"], 5.0, "口感问题")
        conn = payments.connect()
        conn.execute("UPDATE payments SET paid_at='2026-12-06 12:00:00' "
                     "WHERE payment_id IN (?,?)", (p1["payment_id"],
                                                   p2["payment_id"]))
        conn.commit()
        conn.close()
        s = payments.daily_summary("2026-12-06")
        self.assertEqual(s["CASH"]["count"], 2)
        self.assertAlmostEqual(s["CASH"]["amount"], 36.0, places=2)
        self.assertAlmostEqual(s["CASH"]["refunded"], 5.0, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
