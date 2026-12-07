"""遗留 POS 导入测试：解析、映射、幂等、对账。"""
import io
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ.setdefault("CHAXU_DB", os.path.join(BASE, "test_chaxu.db"))

import db  # noqa: E402
from legacy import pos_import  # noqa: E402

CSV = """单号,营业日,时间,商品名称,数量,单价,金额,支付方式
P001,2026-12-01,10:01:00,珍珠奶茶,2,16,32,微信
P001,2026-12-01,10:01:00,芋泥波波,1,19,19,微信
P002,2026-12-01,10:05:00,柠檬茶,1,13,13,现金
P003,2026-12-01,10:09:00,神秘新品,1,20,20,支付宝
P004,2026-12-01,10:11:00,生椰拿铁,1,21,21,刷卡
"""


class LegacyImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db(force=True)
        cls.csv_path = os.path.join(BASE, "samples_pos.csv")
        with io.open(cls.csv_path, "w", encoding="utf-8") as f:
            f.write(CSV)

    @classmethod
    def tearDownClass(cls):
        try:
            os.remove(cls.csv_path)
        except OSError:
            pass

    def test_01_name_mapping(self):
        self.assertEqual(pos_import.map_sku("珍珠奶茶"), "MT001")
        self.assertEqual(pos_import.map_sku("珍珠奶茶(大)"), "MT001")
        self.assertEqual(pos_import.map_sku("芋泥波波"), "MT002")
        self.assertEqual(pos_import.map_sku("百香果茶"), "FT001")
        self.assertIsNone(pos_import.map_sku("神秘新品"))

    def test_02_parse_rows(self):
        rows, errors = pos_import.parse([
            {"单号": "P1", "营业日": "2026-12-01", "时间": "10:00",
             "商品名称": "珍珠奶茶", "数量": "2", "单价": "16", "金额": "32",
             "支付方式": "微信"},
            {"单号": "", "营业日": "2026-12-01", "时间": "10:00",
             "商品名称": "x", "数量": "1", "单价": "1", "金额": "1",
             "支付方式": "现金"},
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(rows[0]["sku"], "MT001")
        self.assertEqual(rows[0]["pay_method"], "WECHAT")

    def test_03_import_and_idempotent(self):
        stats = pos_import.import_file(self.csv_path)
        self.assertEqual(stats["total"], 5)
        self.assertEqual(stats["imported"], 4)          # 神秘新品无映射
        self.assertEqual(stats["unmatched"], 1)
        self.assertEqual(stats["skipped"], 0)
        self.assertAlmostEqual(stats["amount"], 85.0, places=2)

        # 再导一次：全部跳过，订单数不变
        again = pos_import.import_file(self.csv_path)
        self.assertEqual(again["imported"], 0)
        self.assertEqual(again["skipped"], 4)  # 4 行已存在，全部跳过
        conn = pos_import.connect()
        try:
            n = conn.execute("SELECT COUNT(*) c FROM orders WHERE channel='legacy'"
                             ).fetchone()["c"]
        finally:
            conn.close()
        self.assertEqual(n, 3, "P001/P002/P004 共 3 张订单")

    def test_04_reconcile(self):
        report = pos_import.reconcile("2026-12-01")
        self.assertEqual(report["legacy_orders"], 3)
        self.assertAlmostEqual(report["legacy_amount"], 85.0, places=2)
        self.assertIn("diff_amount", report)
        self.assertTrue(any(u["product_name"] == "神秘新品"
                            for u in report["unmatched"]))

    def test_05_dry_run_does_not_write(self):
        conn = pos_import.connect()
        try:
            before = conn.execute("SELECT COUNT(*) c FROM legacy_imports"
                                  ).fetchone()["c"]
        finally:
            conn.close()
        pos_import.import_file(self.csv_path, dry_run=True)
        conn = pos_import.connect()
        try:
            after = conn.execute("SELECT COUNT(*) c FROM legacy_imports"
                                 ).fetchone()["c"]
        finally:
            conn.close()
        self.assertEqual(before, after)

    def test_06_checksum_stable(self):
        a = pos_import.checksum_of(self.csv_path)
        b = pos_import.checksum_of(self.csv_path)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
