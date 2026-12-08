"""RBAC 与审计测试：登录、令牌校验、权限矩阵、审计查询。"""
import os
import sys
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

from core import audit, rbac  # noqa: E402


class RbacTest(unittest.TestCase):
    def setUp(self):
        rbac.init_schema()
        conn = rbac.connect()
        conn.execute("DELETE FROM users")
        conn.commit()
        conn.close()
        rbac.seed_users()

    def test_01_login_success(self):
        r = rbac.login("admin", "admin123")
        self.assertIn("token", r)
        self.assertEqual(r["role"], "admin")
        payload = rbac.verify_token(r["token"])
        self.assertEqual(payload["name"], "admin")

    def test_02_login_wrong_password(self):
        with self.assertRaises(rbac.AuthError):
            rbac.login("admin", "bad")

    def test_03_permission_matrix(self):
        self.assertTrue(rbac.has_permission("admin", "anything.at.all"))
        self.assertTrue(rbac.has_permission("manager", "order.pay"))
        self.assertTrue(rbac.has_permission("manager", "report.read"))
        self.assertFalse(rbac.has_permission("cashier", "material.restock"))
        self.assertTrue(rbac.has_permission("cashier", "kds.finish"))
        self.assertTrue(rbac.has_permission("viewer", "report.read"))
        self.assertFalse(rbac.has_permission("viewer", "order.pay"))

    def test_04_require_token(self):
        admin = rbac.login("admin", "admin123")["token"]
        self.assertEqual(rbac.require(admin, "material.restock")["role"], "admin")
        viewer = rbac.login("viewer", "viewer123")["token"]
        with self.assertRaises(rbac.AuthError):
            rbac.require(viewer, "order.pay")

    def test_05_tampered_token(self):
        token = rbac.login("cashier", "cashier123")["token"]
        body, sig = token.rsplit(".", 1)
        bad = body[:-1] + ("A" if body[-1] != "A" else "B") + "." + sig
        with self.assertRaises(rbac.AuthError):
            rbac.verify_token(bad)

    def test_06_expired_token(self):
        admin = rbac.login("admin", "admin123")
        token, payload = rbac.issue_token(
            {"user_id": 1, "username": "admin", "role": "admin"}, ttl=-10)
        with self.assertRaises(rbac.AuthError):
            rbac.verify_token(token)

    def test_07_create_user_rules(self):
        rbac.create_user("newcash", "123456", "cashier")
        self.assertTrue(rbac.login("newcash", "123456")["token"])
        with self.assertRaises(rbac.AuthError):
            rbac.create_user("x1", "123456", "unknown-role")
        with self.assertRaises(rbac.AuthError):
            rbac.create_user("x2", "123", "cashier")
        with self.assertRaises(rbac.AuthError):
            rbac.create_user("newcash", "123456", "cashier")


class AuditTest(unittest.TestCase):
    def setUp(self):
        audit.init_schema()
        conn = audit.connect()
        conn.execute("DELETE FROM audit_log")
        conn.commit()
        conn.close()

    def test_01_log_and_query(self):
        audit.log("material.restock", "material", "M01", actor="manager",
                  role="manager", before={"stock": 1}, after={"stock": 6},
                  ip="127.0.0.1")
        rows = audit.query(entity="material", entity_id="M01")
        self.assertEqual(len(rows), 1)
        self.assertIn("M01", rows[0]["entity_id"])
        self.assertIn("stock", rows[0]["after"])

    def test_02_filter_by_actor_and_action(self):
        audit.log("order.pay", "order", 1, actor="cashier")
        audit.log("kds.finish", "task", 2, actor="cashier")
        audit.log("order.pay", "order", 3, actor="manager")
        self.assertEqual(len(audit.query(actor="cashier")), 2)
        self.assertEqual(len(audit.query(action="order.pay")), 2)
        self.assertEqual(len(audit.query(actor="manager")), 1)

    def test_03_high_risk(self):
        audit.log("material.restock", "material", "M02", actor="manager")
        audit.log("order.pay", "order", 9, actor="cashier")
        risky = audit.high_risk()
        self.assertTrue(any(r["action"] == "material.restock" for r in risky))

    def test_04_stats(self):
        audit.log("order.pay", "order", 1)
        audit.log("order.pay", "order", 2)
        audit.log("kds.finish", "task", 3, result="FAIL")
        s = audit.stats(days=1)
        self.assertEqual(s["by_action"]["order.pay"], 2)
        self.assertGreaterEqual(s["failed"], 1)

    def test_05_pagination(self):
        for i in range(15):
            audit.log("order.pay", "order", i)
        page1 = audit.query(limit=10, offset=0)
        page2 = audit.query(limit=10, offset=10)
        self.assertEqual(len(page1), 10)
        self.assertEqual(len(page2), 5)
        self.assertNotEqual(page1[0]["audit_id"], page2[0]["audit_id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
