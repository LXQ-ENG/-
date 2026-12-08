"""设备网关：用行协议把云端指令下发给门店里的异构设备。

协议（UTF-8，一行一条，\n 结尾）
    设备 → 网关：HELLO <device_id> <type> <version>
    网关 → 设备：OK <device_id>
    设备 → 网关：PING           网关 → 设备：PONG
    网关 → 设备：CMD <cmd_id> CALL <pickup_no>
    网关 → 设备：CMD <cmd_id> PRINT <base64 文本>
    网关 → 设备：CMD <cmd_id> TASK <json>
    设备 → 网关：ACK <cmd_id>
    设备 → 网关：EVT <json>        （设备主动上报，如制茶机报杯数）

设计要点
    1. 云端不直接连设备，只往 device_outbox 写指令；网关轮询并下发，天然解耦、可重试。
    2. 每台设备一个线程；断线后网关保留注册信息，重连即可继续收指令。
    3. 所有收发都落 device_events 表，便于事后排查"叫号屏为什么没响"。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import socketserver
import sqlite3
import threading
import time

HOST = "127.0.0.1"
PORT = 9100
POLL_INTERVAL = 0.5
IDLE_TIMEOUT = 90
MAX_LINE = 64 * 1024

DEVICE_TYPES = {"screen", "printer", "machine", "tablet"}


# --------------------------------------------------------------------- 数据库
def db_path():
    return os.environ.get(
        "CHAXU_DB", os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "chaxu.db"))


def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    device_id   TEXT PRIMARY KEY,
    device_type TEXT NOT NULL,
    version     TEXT,
    status      TEXT NOT NULL DEFAULT 'OFFLINE',
    last_seen   TEXT,
    remote_addr TEXT
);
CREATE TABLE IF NOT EXISTS device_outbox (
    cmd_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    target_type TEXT NOT NULL,
    device_id   TEXT,
    payload     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'PENDING',
    retries     INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    sent_at     TEXT
);
CREATE TABLE IF NOT EXISTS device_events (
    event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id  TEXT,
    direction  TEXT NOT NULL,
    line       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outbox_status ON device_outbox(status, target_type);
CREATE INDEX IF NOT EXISTS idx_events_device ON device_events(device_id, event_id);
"""


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def init_schema():
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def log_event(device_id, direction, line):
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO device_events(device_id,direction,line,created_at)"
            " VALUES(?,?,?,?)", (device_id, direction, line[:2000], now()))
        conn.commit()
    finally:
        conn.close()


def enqueue(target_type, payload, device_id=None):
    """云端调用：把一条指令写进发件箱，由网关线程异步下发。"""
    if target_type not in DEVICE_TYPES:
        raise ValueError("未知设备类型: %s" % target_type)
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO device_outbox(target_type,device_id,payload,created_at)"
            " VALUES(?,?,?,?)", (target_type, device_id, payload, now()))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def pending_count():
    conn = connect()
    try:
        return conn.execute("SELECT COUNT(*) c FROM device_outbox WHERE "
                            "status='PENDING'").fetchone()["c"]
    finally:
        conn.close()


def devices_snapshot():
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM devices ORDER BY device_id").fetchall()]
    finally:
        conn.close()


# --------------------------------------------------------------------- 注册表
class Registry:
    """device_id -> (socket, type, version, addr)"""

    def __init__(self):
        self._lock = threading.RLock()
        self._conns = {}   # device_id -> {"sock":..., "type":..., "ver":...}

    def register(self, device_id, device_type, version, sock, addr):
        with self._lock:
            self._conns[device_id] = {"sock": sock, "type": device_type,
                                      "ver": version, "addr": addr}
        conn = connect()
        try:
            conn.execute(
                "INSERT INTO devices(device_id,device_type,version,status,"
                "last_seen,remote_addr) VALUES(?,?,?,'ONLINE',?,?) "
                "ON CONFLICT(device_id) DO UPDATE SET device_type=excluded."
                "device_type, version=excluded.version, status='ONLINE',"
                "last_seen=excluded.last_seen, remote_addr=excluded.remote_addr",
                (device_id, device_type, version, now(), addr))
            conn.commit()
        finally:
            conn.close()

    def unregister(self, device_id):
        with self._lock:
            self._conns.pop(device_id, None)
        conn = connect()
        try:
            conn.execute("UPDATE devices SET status='OFFLINE', last_seen=? "
                         "WHERE device_id=?", (now(), device_id))
            conn.commit()
        finally:
            conn.close()

    def touch(self, device_id):
        conn = connect()
        try:
            conn.execute("UPDATE devices SET last_seen=? WHERE device_id=?",
                         (now(), device_id))
            conn.commit()
        finally:
            conn.close()

    def targets(self, target_type):
        """返回该类型所有在线设备的 (id, sock)。"""
        with self._lock:
            return [(d, c["sock"]) for d, c in self._conns.items()
                    if c["type"] == target_type]

    def count(self):
        with self._lock:
            return len(self._conns)


REGISTRY = Registry()


# --------------------------------------------------------------------- 连接
class DeviceHandler(socketserver.StreamRequestHandler):
    timeout = IDLE_TIMEOUT

    def send_line(self, line):
        try:
            self.wfile.write((line + "\n").encode("utf-8"))
            self.wfile.flush()
            return True
        except OSError:
            return False

    def handle(self):
        device_id = None
        try:
            raw = self.rfile.readline(MAX_LINE)
            if not raw:
                return
            line = raw.decode("utf-8", "replace").strip()
            log_event(None, "IN", line)
            parts = line.split()
            if len(parts) < 4 or parts[0].upper() != "HELLO":
                self.send_line("ERR 需要先发送 HELLO <id> <type> <version>")
                return
            _, device_id, device_type, version = parts[:4]
            if device_type not in DEVICE_TYPES:
                self.send_line("ERR 不支持的设备类型 %s" % device_type)
                return
            addr = "%s:%s" % self.client_address[:2]
            REGISTRY.register(device_id, device_type, version, self.connection, addr)
            self.send_line("OK %s" % device_id)
            log_event(device_id, "OUT", "OK %s" % device_id)

            while True:
                raw = self.rfile.readline(MAX_LINE)
                if not raw:
                    break
                msg = raw.decode("utf-8", "replace").strip()
                if not msg:
                    continue
                log_event(device_id, "IN", msg)
                head = msg.split(" ", 1)[0].upper()
                if head == "PING":
                    self.send_line("PONG")
                elif head == "ACK":
                    REGISTRY.touch(device_id)
                elif head == "EVT":
                    self._on_event(device_id, msg[4:].strip())
                elif head == "HELLO":
                    self.send_line("OK %s" % device_id)
                else:
                    self.send_line("ERR 未知指令 %s" % head)
        except (socket.timeout, ConnectionResetError, OSError):
            pass
        finally:
            if device_id:
                REGISTRY.unregister(device_id)

    # -- 设备主动上报
    def _on_event(self, device_id, payload):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            self.send_line("ERR EVT 需要 JSON")
            return
        kind = data.get("type")
        conn = connect()
        try:
            if kind == "cups" and data.get("count") is not None:
                # 制茶机上报出杯数，用于校准单杯工时
                key = "machine_cups_%s" % device_id
                conn.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                             "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             (key, str(int(data["count"]))))
            elif kind == "printed":
                pass
            conn.commit()
        finally:
            conn.close()
        self.send_line("OK EVT")


class DeviceServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


# --------------------------------------------------------------------- 下发线程
def command_line(cmd_id, payload):
    """payload 形如 {"cmd":"CALL","pickup_no":"A001"}，翻译成设备行协议。"""
    cmd = payload.get("cmd")
    if cmd == "CALL":
        return "CMD %d CALL %s" % (cmd_id, payload.get("pickup_no", ""))
    if cmd == "PRINT":
        text = payload.get("text", "")
        b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        return "CMD %d PRINT %s" % (cmd_id, b64)
    if cmd == "TASK":
        body = json.dumps(payload.get("task", {}), ensure_ascii=False,
                          separators=(",", ":"))
        return "CMD %d TASK %s" % (cmd_id, body)
    if cmd == "SHOW":
        return "CMD %d SHOW %s" % (cmd_id, payload.get("text", ""))
    return "CMD %d NOOP" % cmd_id


class OutboxWorker(threading.Thread):
    """轮询 device_outbox，把 PENDING 指令发给对应类型的设备。"""

    def __init__(self, interval=POLL_INTERVAL):
        super().__init__(daemon=True, name="outbox-worker")
        self.interval = interval
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        while not self._stop.is_set():
            try:
                self._round()
            except Exception as exc:  # 网关不能因为单条指令崩掉
                log_event(None, "ERR", "outbox worker: %r" % (exc,))
            self._stop.wait(self.interval)

    def _round(self):
        conn = connect()
        try:
            rows = conn.execute(
                "SELECT * FROM device_outbox WHERE status='PENDING' "
                "ORDER BY cmd_id LIMIT 50").fetchall()
        finally:
            conn.close()
        if not rows:
            return
        for row in rows:
            payload = json.loads(row["payload"])
            targets = REGISTRY.targets(row["target_type"])
            if row["device_id"]:
                targets = [t for t in targets if t[0] == row["device_id"]]
            if not targets:
                self._retry(row, "无在线设备")
                continue
            line = command_line(row["cmd_id"], payload)
            ok = False
            for device_id, sock in targets:
                try:
                    sock.sendall((line + "\n").encode("utf-8"))
                    log_event(device_id, "OUT", line)
                    ok = True
                except OSError:
                    log_event(device_id, "ERR", "send failed")
            if ok:
                self._mark_sent(row["cmd_id"])
            else:
                self._retry(row, "发送失败")

    def _mark_sent(self, cmd_id):
        conn = connect()
        try:
            conn.execute("UPDATE device_outbox SET status='SENT', sent_at=? "
                         "WHERE cmd_id=?", (now(), cmd_id))
            conn.commit()
        finally:
            conn.close()

    def _retry(self, row, reason):
        retries = row["retries"] + 1
        status = "FAILED" if retries >= 5 else "PENDING"
        conn = connect()
        try:
            conn.execute("UPDATE device_outbox SET retries=?, status=? "
                         "WHERE cmd_id=?", (retries, status, row["cmd_id"]))
            conn.commit()
        finally:
            conn.close()
        log_event(row["device_id"], "ERR", "retry %d: %s" % (retries, reason))


# --------------------------------------------------------------------- 启动
def start(host=HOST, port=PORT, background=False):
    """启动网关（测试里 background=True 直接在当前进程开线程）。"""
    init_schema()
    server = DeviceServer((host, port), DeviceHandler)
    worker = OutboxWorker()
    worker.start()
    t = threading.Thread(target=server.serve_forever, daemon=True,
                         name="device-server")
    t.start()
    if background:
        return server, worker
    print("设备网关已启动 tcp://%s:%d" % (host, port))
    print("  协议：HELLO <id> <type> <version> / PING / ACK <cmd_id> / EVT <json>")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        worker.stop()
        server.shutdown()


def main():
    ap = argparse.ArgumentParser(description="茶序设备网关")
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args()
    start(args.host, args.port)


if __name__ == "__main__":
    main()
