"""会员域测试：注册校验、积分倍率、升级、兑换、统计。"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

from core import members  # noqa: E402


class MemberTest(unittest.TestCase):
    def setUp(self):
        members.init_schema()
        conn = members.connect()
        conn.execute("DELETE FROM member_events")
        conn.execute("DELETE FROM members")
        conn.commit()
        conn.close()

    def test_01_register_and_duplicate(self):
        m = members.register("13800000001", "小李")
        self.assertEqual(m["level"], "NORMAL")
        self.assertEqual(m["points"], 0)
        with self.assertRaises(members.MemberError):
            members.register("13800000001")

    def test_02_invalid_phone(self):
        for bad in ("12345", "23800000001", "1380000000a", ""):
            with self.assertRaises(members.MemberError):
                members.register(bad)

    def test_03_points_by_level(self):
        m = members.register("13800000002")
        m = members.add_spend(m["member_id"], 100)
        self.assertEqual(m["points"], 100)          # NORMAL 1 倍
        self.assertEqual(m["level"], "NORMAL")
        m = members.add_spend(m["member_id"], 150)  # 累计 250 → 银卡
        self.assertEqual(m["level"], "SILVER")
        self.assertEqual(m["points"], 100 + int(150 * 1.2))
        m = members.add_spend(m["member_id"], 800)  # 累计 1050 → 金卡
        self.assertEqual(m["level"], "GOLD")
        self.assertEqual(m["total_spent"], 1050.0)

    def test_04_level_boundary(self):
        self.assertEqual(members.level_of(0), "NORMAL")
        self.assertEqual(members.level_of(199.99), "NORMAL")
        self.assertEqual(members.level_of(200), "SILVER")
        self.assertEqual(members.level_of(999.99), "SILVER")
        self.assertEqual(members.level_of(1000), "GOLD")
        self.assertEqual(members.level_of(5000), "BLACK")

    def test_05_redeem(self):
        m = members.register("13800000003")
        members.add_spend(m["member_id"], 500)      # 500 元 → 银卡，1.2 倍 → 600 分
        m = members.redeem_points(m["member_id"], 300)
        self.assertEqual(m["points"], 300)
        with self.assertRaises(members.MemberError):
            members.redeem_points(m["member_id"], 9999)
        with self.assertRaises(members.MemberError):
            members.redeem_points(m["member_id"], 0)

    def test_06_history_and_stats(self):
        m = members.register("13800000004")
        members.add_spend(m["member_id"], 1200)
        h = members.history(m["member_id"])
        kinds = [x["kind"] for x in h]
        self.assertIn("REGISTER", kinds)
        self.assertIn("SPEND", kinds)
        self.assertIn("LEVEL_UP", kinds)
        s = members.stats()
        self.assertGreaterEqual(s["total"], 1)
        self.assertIn("GOLD", s["by_level"])

    def test_07_negative_spend(self):
        m = members.register("13800000005")
        with self.assertRaises(members.MemberError):
            members.add_spend(m["member_id"], -1)

    def test_08_top_members(self):
        a = members.register("13800000006")
        b = members.register("13800000007")
        members.add_spend(a["member_id"], 300)
        members.add_spend(b["member_id"], 900)
        top = members.top_members(2)
        self.assertEqual(top[0]["phone"], "13800000007")


if __name__ == "__main__":
    unittest.main(verbosity=2)
