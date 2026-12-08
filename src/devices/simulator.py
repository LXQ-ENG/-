"""设备模拟器：在一台电脑上模拟叫号屏 / 打印机 / 制茶机，便于联调。

用法：
    python -m devices.simulator --type screen --id SCR-01
    python -m devices.simulator --type printer --id PRN-01
    python -m devices.simulator --type machine --id MCH-01 --cups 3
"""
from __future__ import annotations

import argparse
import base64
import json
import socket
import sys
import threading
import time

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9100


class Simulator:
    def __init__(self, device_id, device_type, host=DEFAULT_HOST, port=DEFAULT_PORT,
                 heart_beat=20.0, auto_ack=True, cups=0, verbose=True):
        self.device_id = device_id
        self.device_type = device_type
        self.host = host
        self.port = port
        self.heart_beat = heart_beat
        self.auto_ack = auto_ack
        self.cups = cups
        self.verbose = verbose
        self.sock = None
        self._stop = threading.Event()
        self.received = []          # 测试断言用
        self.connected = False

    # ---------------------------------------------------------------- 连接
    def connect(self, retries=5, backoff=0.8):
        for i in range(retries):
            try:
                s = socket.create_connection((self.host, self.port), timeout=10)
                s.settimeout(None)
                self.sock = s
                self._send("HELLO %s %s 1.0" % (self.device_id, self.device_type))
                reply = self._recv()
                if not reply.startswith("OK"):
                    raise RuntimeError("握手失败: %s" % reply)
                self.connected = True
                self._log("已连接 %s:%d，握手成功" % (self.host, self.port))
                return True
            except Exception as exc:
                self._log("连接失败(%d/%d): %s" % (i + 1, retries, exc))
                time.sleep(backoff * (i + 1))
        return False

    def _send(self, line):
        self.sock.sendall((line + "\n").encode("utf-8"))

    def _recv(self):
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        return buf.decode("utf-8", "replace").strip()

    # ---------------------------------------------------------------- 主循环
    def run(self, duration=None):
        if not self.connect():
            return False
        start = time.time()
        last_ping = time.time()
        try:
            while not self._stop.is_set():
                if duration and time.time() - start > duration:
                    break
                if time.time() - last_ping > self.heart_beat:
                    self._send("PING")
                    last_ping = time.time()
                line = self._recv_line(timeout=1.0)
                if line:
                    self.handle(line)
                if self.cups and self.device_type == "machine":
                    self.report_cups()
                    self.cups = 0
        finally:
            self.close()
        return True

    def _recv_line(self, timeout=1.0):
        self.sock.settimeout(timeout)
        try:
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = self.sock.recv(4096)
                if not chunk:
                    return ""
                buf += chunk
            return buf.decode("utf-8", "replace").strip()
        except socket.timeout:
            return ""
        except OSError:
            return ""

    # ---------------------------------------------------------------- 处理指令
    def handle(self, line):
        self.received.append(line)
        self._log("收到: %s" % line)
        parts = line.split(" ", 3)
        if len(parts) < 3 or parts[0] != "CMD":
            return
        cmd_id, kind = parts[1], parts[2]
        arg = parts[3] if len(parts) > 3 else ""
        if kind == "CALL":
            self._log("  → 叫号屏显示 %s，语音播报" % arg)
        elif kind == "PRINT":
            try:
                text = base64.b64decode(arg).decode("utf-8")
            except Exception:
                text = arg
            self._log("  → 打印机出票:\n%s" % text)
        elif kind == "TASK":
            try:
                task = json.loads(arg)
                self._log("  → 后厨终端新任务: %s" % json.dumps(task, ensure_ascii=False))
            except json.JSONDecodeError:
                self._log("  → 任务 JSON 解析失败")
        elif kind == "SHOW":
            self._log("  → 屏幕文本: %s" % arg)
        if self.auto_ack:
            self._send("ACK %s" % cmd_id)

    def report_cups(self, count=None):
        n = count if count is not None else self.cups
        payload = json.dumps({"type": "cups", "count": n})
        self._send("EVT %s" % payload)
        self._log("上报出杯数 %d" % n)

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.connected = False

    def stop(self):
        self._stop.set()

    def _log(self, msg):
        if self.verbose:
            print("[%s] %s" % (self.device_id, msg), flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="茶序设备模拟器")
    ap.add_argument("--type", required=True,
                    choices=["screen", "printer", "machine", "tablet"])
    ap.add_argument("--id", required=True)
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--duration", type=float, default=0,
                    help="运行秒数，0 表示一直运行")
    ap.add_argument("--cups", type=int, default=0,
                    help="制茶机上报的出杯数（一次性）")
    args = ap.parse_args(argv)
    sim = Simulator(args.id, args.type, args.host, args.port, cups=args.cups)
    ok = sim.run(duration=args.duration or None)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
