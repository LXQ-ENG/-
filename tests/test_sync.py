"""边缘同步测试：排队、提交、冲突检测、冲突消解。"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ.setdefault("CHAXU_DB", os.path.join(BASE, "test_chaxu.db"))

from edge import sync  # noqa: E402


class EdgeSyncTest(unittest.TestCase):
    def setUp(self):
        sync.init_schema()
        conn = sync.connect()
        for t in ("edge_mutations", "edge_conflicts", "entity_versions"):
            conn.execute("DELETE FROM %s" % t)
        conn.commit()
        conn.close()

    def test_01_enqueue_and_drain_success(self):
        sync.enqueue("finish_task", "task", 1001, {"status": "DONE"})
        self.assertEqual(sync.queue_depth(), 1)
        calls = []

        def handler(op, entity, eid, payload, base):
            calls.append((op, eid, payload, base))
            return True, {"ok": True}

        stats = sync.drain(handler)
        self.assertEqual(stats["synced"], 1)
        self.assertEqual(sync.queue_depth(), 0)
        self.assertEqual(calls[0][0], "finish_task")
        self.assertEqual(sync.version_of("task", 1001), 1)

    def test_02_conflict_detected_when_remote_newer(self):
        # 云端版本已经被改到 3，本地基于版本 0 提交
        for _ in range(3):
            sync.bump_version("order", 2002)
        sync.enqueue("pickup", "order", 2002, {"pickup_no": "A002"}, base_version=0)
        stats = sync.drain(lambda *a: (True, {}))
        self.assertEqual(stats["conflict"], 1)
        cs = sync.conflicts()
        self.assertEqual(len(cs), 1)
        self.assertEqual(cs[0]["entity"], "order")
        self.assertEqual(cs[0]["remote_version"], 3)
        self.assertEqual(cs[0]["resolution"], "UNRESOLVED")

    def test_03_resolve_conflict(self):
        sync.bump_version("order", 2003)
        sync.enqueue("pickup", "order", 2003, {"x": 1}, base_version=0)
        sync.drain(lambda *a: (True, {}))
        cid = sync.conflicts()[0]["id"]
        sync.resolve_conflict(cid, "LOCAL")
        self.assertEqual(sync.conflicts(), [])
        self.assertEqual(len(sync.conflicts(unresolved_only=False)), 1)

    def test_04_failed_handler_keeps_retry(self):
        sync.enqueue("create_order", "order", 3003, {"amount": 16})

        def boom(*a):
            raise ConnectionError("云端不可达")

        stats = sync.drain(boom)
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(sync.queue_depth(), 1, "失败应保留在队列里重试")

    def test_05_ordering_fifo(self):
        for i in range(5):
            sync.enqueue("op%d" % i, "order", 4000 + i, {"i": i})
        seen = []

        def handler(op, entity, eid, payload, base):
            seen.append(op)
            return True, {}

        sync.drain(handler)
        self.assertEqual(seen, ["op0", "op1", "op2", "op3", "op4"])

    def test_06_invalid_resolution(self):
        with self.assertRaises(ValueError):
            sync.resolve_conflict(1, "WHATEVER")


if __name__ == "__main__":
    unittest.main(verbosity=2)
