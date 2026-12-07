"""设备网关协议测试：握手、心跳、指令下发、设备上报、重连。"""
import os
import socket
import sys
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ.setdefault("CHAXU_DB", os.path.join(BASE, "test_chaxu.db"))

from devices import gateway, simulator  # noqa: E402


class DeviceGatewayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.worker = gateway.start("127.0.0.1", 0, background=True)
        cls.port = cls.server.server_address[1]
        gateway.init_schema()

    @classmethod
    def tearDownClass(cls):
        cls.worker.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def make_device(self, dtype, did):
        sim = simulator.Simulator(did, dtype, "127.0.0.1", self.port, verbose=False)
        self.assertTrue(sim.connect(), "模拟器握手失败")
        return sim

    def drain_once(self):
        self.worker._round()

    def test_01_handshake_registers_device(self):
        sim = self.make_device("screen", "SCR-T1")
        try:
            time.sleep(0.3)
            rows = {r["device_id"]: r for r in gateway.devices_snapshot()}
            self.assertIn("SCR-T1", rows)
            self.assertEqual(rows["SCR-T1"]["status"], "ONLINE")
            self.assertEqual(rows["SCR-T1"]["device_type"], "screen")
        finally:
            sim.close()

    def test_02_call_command_delivered(self):
        sim = self.make_device("screen", "SCR-T2")
        try:
            time.sleep(0.3)
            gateway.enqueue("screen", '{"cmd":"CALL","pickup_no":"A007"}')
            self.drain_once()
            time.sleep(0.3)
            sim.sock.settimeout(2)
            line = sim._recv_line(timeout=2)
            self.assertIn("CALL A007", line)
            self.assertTrue(line.startswith("CMD "))
        finally:
            sim.close()

    def test_03_print_command_base64(self):
        sim = self.make_device("printer", "PRN-T1")
        try:
            time.sleep(0.3)
            gateway.enqueue("printer", '{"cmd":"PRINT","text":"A008 招牌珍珠奶茶 x2"}')
            self.drain_once()
            sim.sock.settimeout(2)
            line = sim._recv_line(timeout=2)
            self.assertIn("PRINT", line)
            first = line.splitlines()[0]
            encoded = first.split("PRINT ", 1)[1].strip()
            text = __import__("base64").b64decode(encoded).decode("utf-8")
            self.assertIn("招牌珍珠奶茶", text)
            sim.handle(line)                       # 解 base64 并回 ACK
        finally:
            sim.close()

    def test_04_ping_pong(self):
        sim = self.make_device("tablet", "TAB-T1")
        try:
            sim._send("PING")
            reply = sim._recv_line(timeout=2)
            self.assertEqual(reply, "PONG")
        finally:
            sim.close()

    def test_05_reject_bad_handshake(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        try:
            s.sendall(b"HELLO X\n")
            data = s.recv(200).decode()
            self.assertIn("ERR", data)
        finally:
            s.close()

    def test_06_outbox_retry_when_offline(self):
        # 没有在线打印机时，指令不能被标记为已发送
        marker = "offline-%d" % id(self)
        gateway.enqueue("printer", '{"cmd":"PRINT","text":"%s"}' % marker)
        self.drain_once()
        conn = gateway.connect()
        try:
            row = conn.execute(
                "SELECT status, retries FROM device_outbox WHERE payload LIKE ?",
                ("%" + marker + "%",)).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row, "指令未入发件箱")
        self.assertNotEqual(row["status"], "SENT", "无在线设备时不应标记已发送")
        self.assertGreaterEqual(row["retries"], 1, "应累加重试次数")


if __name__ == "__main__":
    unittest.main(verbosity=2)
