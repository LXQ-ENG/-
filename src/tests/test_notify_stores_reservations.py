"""通知、多门店、预约三个模块的测试。"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["CHAXU_DB"] = os.path.join(BASE, "test_chaxu.db")

import db  # noqa: E402
from core import notify, reservations, stores  # noqa: E402


class NotifyTest(unittest.TestCase):
    def setUp(self):
        notify.init_schema()
        conn = notify.connect()
        conn.execute("DELETE FROM notify_queue")
        conn.execute("DELETE FROM notify_log")
        conn.commit()
        conn.close()

    def test_01_template_render(self):
        t = notify.template("ORDER_PAID")
        self.assertIn("{pickup_no}", t["body"])
        body = notify.render(t["body"], {"pickup_no": "A001", "amount": 32})
        self.assertIn("A001", body)
        self.assertIn("32", body)

    def test_02_missing_placeholder_kept(self):
        body = notify.render("你好 {name}，订单 {code}", {"name": "小李"})
        self.assertIn("小李", body)
        self.assertIn("{code}", body)

    def test_03_enqueue_and_dispatch(self):
        notify.enqueue("ORDER_PAID", "13800000001",
                       {"pickup_no": "A002", "amount": 19, "eta": 3})
        self.assertEqual(notify.stats().get("PENDING"), 1)
        r = notify.dispatch()
        self.assertEqual(r["sent"], 1)
        self.assertEqual(notify.stats().get("SENT"), 1)

    def test_04_dispatch_failure_retries(self):
        notify.enqueue("CALL", "screen", {"pickup_no": "A003"})
        r = notify.dispatch(handler=lambda *a: (_ for _ in ()).throw(RuntimeError("网关超时")))
        self.assertEqual(r["failed"], 1)
        self.assertEqual(notify.stats().get("PENDING"), 1)

    def test_05_unknown_template(self):
        with self.assertRaises(notify.NotifyError):
            notify.enqueue("NOT_EXIST", "x")

    def test_06_helpers(self):
        notify.notify_order_paid("A004", 21, 5, phone="13800000002")
        notify.notify_ready("A004")
        notify.notify_call("A004")
        rows = notify.list_queue()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["body"] for r in rows))


class StoreTest(unittest.TestCase):
    def setUp(self):
        stores.init_schema()
        conn = stores.connect()
        conn.execute("DELETE FROM transfers")
        conn.execute("DELETE FROM store_stock")
        conn.execute("DELETE FROM stores")
        conn.commit()
        conn.close()
        db.DB_PATH = os.environ["CHAXU_DB"]
        db.init_db()
        stores.init_schema()
        stores.set_stock("S01", "M01", 20)
        stores.set_stock("S02", "M01", 5)

    def test_01_seed_stores(self):
        lst = stores.list_stores()
        self.assertEqual(len(lst), 3)
        self.assertEqual(lst[0]["status"], "OPEN")

    def test_02_stock_and_low(self):
        self.assertEqual(stores.stock_of("S01")[0]["qty"], 20)
        lows = stores.low_stock()
        self.assertTrue(any(l["store_id"] == "S02" for l in lows))

    def test_03_create_transfer_and_approve(self):
        t = stores.create_transfer("S01", "S02", "M01", 8, "调拨测试")
        self.assertEqual(t["status"], "PENDING")
        done = stores.approve_transfer(t["transfer_id"], operator="manager")
        self.assertEqual(done["status"], "APPROVED")
        self.assertEqual(stores.stock_of("S01")[0]["qty"], 12)
        self.assertEqual(stores.stock_of("S02")[0]["qty"], 13)

    def test_04_insufficient_stock(self):
        with self.assertRaises(stores.StoreError):
            stores.create_transfer("S02", "S01", "M01", 99)

    def test_05_same_store_rejected(self):
        with self.assertRaises(stores.StoreError):
            stores.create_transfer("S01", "S01", "M01", 1)

    def test_06_closed_store_rejected(self):
        stores.set_status("S02", "CLOSED")
        with self.assertRaises(stores.StoreError):
            stores.create_transfer("S01", "S02", "M01", 1)
        stores.set_status("S02", "OPEN")

    def test_07_double_approve(self):
        t = stores.create_transfer("S01", "S02", "M01", 2)
        stores.approve_transfer(t["transfer_id"])
        with self.assertRaises(stores.StoreError):
            stores.approve_transfer(t["transfer_id"])

    def test_08_reject(self):
        t = stores.create_transfer("S01", "S02", "M01", 3)
        r = stores.reject_transfer(t["transfer_id"])
        self.assertEqual(r["status"], "REJECTED")
        self.assertEqual(stores.stock_of("S01")[0]["qty"], 20)

    def test_09_region_summary(self):
        rows = stores.region_summary()
        self.assertTrue(any(r["region"] == "城南" for r in rows))


class ReservationTest(unittest.TestCase):
    DAY = "2030-01-01"

    def setUp(self):
        reservations.init_schema()
        conn = reservations.connect()
        conn.execute("DELETE FROM reservations")
        conn.execute("DELETE FROM reservation_slots")
        conn.commit()
        conn.close()
        reservations.make_slots("S01", self.DAY, capacity=2)

    def test_01_slots_created(self):
        slots = reservations.availability("S01", self.DAY)
        self.assertGreaterEqual(len(slots), 20)
        self.assertTrue(all(s["remain"] == 2 for s in slots))

    def test_02_book_and_capacity(self):
        slots = reservations.availability("S01", self.DAY)
        sid = slots[0]["slot_id"]
        r1 = reservations.book(1, "S01", sid)
        reservations.book(2, "S01", sid)
        with self.assertRaises(reservations.ReserveError):
            reservations.book(3, "S01", sid)
        self.assertEqual(r1["status"], "BOOKED")
        after = [s for s in reservations.availability("S01", self.DAY)
                 if s["slot_id"] == sid][0]
        self.assertEqual(after["remain"], 0)

    def test_03_duplicate_booking(self):
        sid = reservations.availability("S01", self.DAY)[0]["slot_id"]
        reservations.book(1, "S01", sid)
        with self.assertRaises(reservations.ReserveError):
            reservations.book(1, "S01", sid)

    def test_04_cancel_releases(self):
        sid = reservations.availability("S01", self.DAY)[0]["slot_id"]
        r = reservations.book(1, "S01", sid)
        reservations.cancel(r["reservation_id"])
        after = [s for s in reservations.availability("S01", self.DAY)
                 if s["slot_id"] == sid][0]
        self.assertEqual(after["remain"], 2)

    def test_05_check_in(self):
        sid = reservations.availability("S01", self.DAY)[0]["slot_id"]
        r = reservations.book(1, "S01", sid)
        c = reservations.check_in(r["reservation_id"])
        self.assertEqual(c["status"], "CHECKED_IN")
        with self.assertRaises(reservations.ReserveError):
            reservations.check_in(r["reservation_id"])

    def test_06_expired_slot(self):
        reservations.make_slots("S02", "2020-01-01", capacity=5)
        slots = reservations.availability("S02", "2020-01-01")
        with self.assertRaises(reservations.ReserveError):
            reservations.book(1, "S02", slots[0]["slot_id"])

    def test_07_stats(self):
        sid = reservations.availability("S01", self.DAY)[0]["slot_id"]
        reservations.book(1, "S01", sid)
        s = reservations.stats(self.DAY)
        self.assertEqual(s["booked"], 1)
        self.assertIn("BOOKED", s["by_status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
