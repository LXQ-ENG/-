"""分析、备份、导出工具的测试。"""
import json
import os
import shutil
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

import db  # noqa: E402
from core import analytics  # noqa: E402
from tools import backup, export  # noqa: E402

DATE = "2026-12-08"


def build_data():
    db.DB_PATH = os.environ["CHAXU_DB"]
    db.init_db(force=True)
    conn = db.connect()
    rows = [
        (1, 32.0, DATE + " 10:05:00", [("MT001", 2), ("MT002", 1)]),
        (1, 19.0, DATE + " 10:30:00", [("MT002", 1)]),
        (1, 15.0, DATE + " 14:00:00", [("FT001", 1)]),
        (2, 40.0, DATE + " 14:20:00", [("MT001", 1), ("FT002", 2)]),
        (None, 12.0, DATE + " 20:00:00", [("FT002", 1)]),
    ]
    for member_id, amount, created, items in rows:
        cur = conn.execute(
            "INSERT INTO orders(pickup_no,channel,status,amount,created_at,"
            "paid_at,done_at,member_id) VALUES(?,?,?,?,?,?,?,?)",
            ("T%d" % cur_index(conn), "miniapp", "DONE", amount, created,
             created, created, member_id))
        oid = cur.lastrowid
        for sku, qty in items:
            conn.execute("INSERT INTO order_items(order_id,sku,qty,sugar,ice,"
                         "toppings) VALUES(?,?,?,?,?,?)",
                         (oid, sku, qty, "半糖", "少冰", ""))
    conn.commit()
    conn.close()


_counter = {"n": 0}


def cur_index(conn):
    _counter["n"] += 1
    return _counter["n"]


class AnalyticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_data()

    def test_01_repurchase(self):
        r = analytics.repurchase(days=30)
        self.assertEqual(r["buyers"], 2)          # member 1 与 member 2
        self.assertEqual(r["repeat_buyers"], 1)   # member 1 下过 3 单
        self.assertAlmostEqual(r["repurchase_rate"], 0.5, places=2)

    def test_02_hour_heatmap(self):
        rows = analytics.hour_heatmap(DATE)
        hours = {r["hour"]: r for r in rows}
        self.assertEqual(hours[10]["orders"], 2)
        self.assertEqual(hours[14]["orders"], 2)
        self.assertEqual(hours[10]["cups"], 3 + 1)   # 10:05 两杯 + 10:30 一杯

    def test_03_affinity(self):
        pairs = analytics.basket_affinity(days=30)
        keys = {tuple(p["pair"]): p["count"] for p in pairs}
        self.assertEqual(keys[("MT001", "MT002")], 1)

    def test_04_ticket_distribution(self):
        t = analytics.ticket_distribution(days=30)
        self.assertEqual(t["orders"], 5)
        self.assertEqual(t["buckets"]["<15"], 1)
        self.assertEqual(t["buckets"][">=30"], 2)
        self.assertGreater(t["avg_ticket"], 0)

    def test_05_overview(self):
        o = analytics.overview(days=30)
        for key in ("repurchase", "heatmap", "affinity", "tickets"):
            self.assertIn(key, o)


class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_data()
        cls.dir = os.path.join(BASE, "_backup_test")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_01_backup_creates_file(self):
        info = backup.backup(os.environ["CHAXU_DB"], self.dir)
        self.assertTrue(os.path.exists(info["file"]))
        self.assertEqual(len(info["sha256"]), 64)
        self.assertGreater(info["bytes"], 0)

    def test_02_list_and_checksum(self):
        backup.backup(os.environ["CHAXU_DB"], self.dir)
        rows = backup.list_backups(self.dir)
        self.assertGreaterEqual(len(rows), 1)
        self.assertTrue(all(r["sha256_ok"] for r in rows))

    def test_03_prune(self):
        for _ in range(3):
            backup.backup(os.environ["CHAXU_DB"], self.dir, tag="p")
        removed = backup.prune(keep=1, out_dir=self.dir)
        self.assertGreaterEqual(len(removed), 1)
        self.assertEqual(len(backup.list_backups(self.dir)), 1)

    def test_04_restore(self):
        info = backup.backup(os.environ["CHAXU_DB"], self.dir)
        result = backup.restore(info["file"], os.environ["CHAXU_DB"])
        self.assertGreater(result["tables"], 5)

    def test_05_restore_missing_file(self):
        with self.assertRaises(SystemExit):
            backup.restore(os.path.join(self.dir, "not-exist.db"),
                           os.environ["CHAXU_DB"])


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_data()
        cls.out = os.path.join(BASE, "_export_test")
        os.makedirs(cls.out, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_01_export_orders_csv(self):
        path = export.export_orders(DATE, self.out)
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().strip().splitlines()
        self.assertEqual(lines[0].split(",")[0], "order_id")
        self.assertEqual(len(lines), 6)          # 表头 + 5 单

    def test_02_export_items(self):
        path = export.export_items(DATE, self.out)
        with open(path, encoding="utf-8-sig") as f:
            rows = f.read().strip().splitlines()
        self.assertGreaterEqual(len(rows), 6)

    def test_03_export_reports_json(self):
        import reports.etl as etl
        etl.run(DATE)
        path = export.export_reports(DATE, self.out)
        data = json.load(open(path, encoding="utf-8"))
        self.assertIn("daily", data)
        self.assertIn("hourly", data)

    def test_04_pack_zip(self):
        files = [export.export_orders(DATE, self.out)]
        z = export.pack(files, os.path.join(self.out, "pack.zip"))
        self.assertTrue(os.path.exists(z))
        import zipfile
        with zipfile.ZipFile(z) as f:
            self.assertEqual(len(f.namelist()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
