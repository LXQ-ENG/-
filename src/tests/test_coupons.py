"""优惠券测试：发券、门槛校验、折扣计算、核销、过期。"""
import os
import sys
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

from core import coupons, members  # noqa: E402


class CouponTest(unittest.TestCase):
    def setUp(self):
        coupons.init_schema()
        coupons.seed_templates()
        conn = coupons.connect()
        conn.execute("DELETE FROM coupons")
        conn.commit()
        conn.close()
        members.init_schema()

    def test_01_seed_templates(self):
        conn = coupons.connect()
        try:
            n = conn.execute("SELECT COUNT(*) c FROM coupon_templates").fetchone()["c"]
        finally:
            conn.close()
        self.assertGreaterEqual(n, 4)

    def test_02_issue_and_get(self):
        c = coupons.issue("CP-NEW5")
        self.assertTrue(c["code"].startswith("CX"))
        self.assertEqual(c["status"], "UNUSED")
        self.assertEqual(c["kind"], "AMOUNT")
        self.assertGreater(c["expire_at"], coupons.now())

    def test_03_issue_unknown_template(self):
        with self.assertRaises(coupons.CouponError):
            coupons.issue("NOT-EXIST")

    def test_04_min_amount_gate(self):
        c = coupons.issue("CP-FULL20")
        ok, reason, d = coupons.validate(c["code"], amount=10)
        self.assertFalse(ok)
        self.assertIn("最低消费", reason)
        ok, reason, d = coupons.validate(c["code"], amount=25)
        self.assertTrue(ok)
        self.assertEqual(d, 3.0)

    def test_05_discount_coupon(self):
        c = coupons.issue("CP-90")
        ok, _r, d = coupons.validate(c["code"], amount=100)
        self.assertTrue(ok)
        self.assertAlmostEqual(d, 10.0, places=2)

    def test_06_redeem_once(self):
        c = coupons.issue("CP-NEW5")
        r = coupons.redeem(c["code"], order_id=1, amount=30)
        self.assertEqual(r["discount"], 5.0)
        ok, reason, _d = coupons.validate(c["code"], amount=30)
        self.assertFalse(ok)
        self.assertIn("已使用", reason)

    def test_07_member_ownership(self):
        m1 = members.register("13900000001")
        c = coupons.issue("CP-NEW5", member_id=m1["member_id"])
        ok, reason, _ = coupons.validate(c["code"], member_id=99999, amount=30)
        self.assertFalse(ok)
        self.assertIn("不属于", reason)

    def test_08_expire_scan(self):
        c = coupons.issue("CP-FULL20")
        conn = coupons.connect()
        conn.execute("UPDATE coupons SET expire_at='2020-01-01 00:00:00' "
                     "WHERE code=?", (c["code"],))
        conn.commit()
        conn.close()
        n = coupons.expire_scan()
        self.assertGreaterEqual(n, 1)
        ok, reason, _ = coupons.validate(c["code"], amount=99)
        self.assertFalse(ok)
        self.assertIn("过期", reason)

    def test_09_list_and_stats(self):
        m = members.register("13900000002")
        c1 = coupons.issue("CP-NEW5", member_id=m["member_id"])
        coupons.issue("CP-90", member_id=m["member_id"])
        lst = coupons.list_for_member(m["member_id"])
        self.assertEqual(len(lst), 2)
        coupons.redeem(c1["code"], amount=50, member_id=m["member_id"])
        used = coupons.list_for_member(m["member_id"], status="USED")
        self.assertEqual(len(used), 1)
        self.assertIn("USED", coupons.stats())

    def test_10_unknown_code(self):
        ok, reason, d = coupons.validate("CXNOTEXIST", amount=100)
        self.assertFalse(ok)
        self.assertEqual(d, 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
