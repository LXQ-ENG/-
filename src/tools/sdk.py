"""命令行/脚本调用的 API 客户端 SDK（仅标准库）。

示例：
    from tools.sdk import ChaXuClient
    c = ChaXuClient("http://127.0.0.1:8000")
    order = c.create_order([{"sku": "MT001", "qty": 2}])
    c.pay(order["order_id"])
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__("[%s] %s" % (status, message))
        self.status = status
        self.message = message


class ChaXuClient:
    def __init__(self, base="http://127.0.0.1:8000", token=None, timeout=15):
        self.base = base.rstrip("/")
        self.token = token
        self.timeout = timeout

    # ---------------------------------------------------------------- 底层
    def _request(self, method, path, body=None, params=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            payload = e.read().decode("utf-8", "replace")
            try:
                msg = json.loads(payload).get("error", payload)
            except Exception:
                msg = payload
            raise ApiError(e.code, msg)

    def get(self, path, **params):
        return self._request("GET", path, params=params or None)

    def post(self, path, body=None):
        return self._request("POST", path, body or {})

    # ---------------------------------------------------------------- 业务
    def health(self):
        return self.get("/api/health")

    def store(self):
        return self.get("/api/store")

    def menu(self):
        return self.get("/api/menu")

    def create_order(self, items, member_id=None, coupon_code=None,
                     channel="miniapp"):
        body = {"items": items, "channel": channel}
        if member_id:
            body["member_id"] = member_id
        if coupon_code:
            body["coupon_code"] = coupon_code
        return self.post("/api/orders", body)

    def pay(self, order_id):
        return self.post("/api/orders/%d/pay" % int(order_id))

    def order(self, order_id):
        return self.get("/api/orders/%d" % int(order_id))["order"]

    def kds(self):
        return self.get("/api/kds")["tasks"]

    def finish_task(self, task_id):
        return self.post("/api/kds/%d/finish" % int(task_id))

    def call_next(self):
        return self.post("/api/call")

    def pickup(self, pickup_no):
        return self.post("/api/pickup", {"pickup_no": pickup_no})

    def register_member(self, phone, nickname=""):
        return self.post("/api/members", {"phone": phone, "nickname": nickname})

    def issue_coupon(self, template_id, member_id=None):
        body = {"template_id": template_id}
        if member_id:
            body["member_id"] = member_id
        return self.post("/api/coupons/issue", body)

    def login(self, username, password):
        r = self.post("/api/auth/login", {"username": username,
                                          "password": password})
        self.token = r["token"]
        return r

    def stores(self):
        return self.get("/api/stores")["stores"]

    def create_transfer(self, from_store, to_store, material_id, qty):
        return self.post("/api/transfers", {
            "from_store": from_store, "to_store": to_store,
            "material_id": material_id, "qty": qty})["transfer"]

    def slots(self, store_id, day):
        return self.get("/api/reservations/slots/%s/%s" % (store_id, day))["slots"]

    def reserve(self, member_id, store_id, slot_id):
        return self.post("/api/reservations", {
            "member_id": member_id, "store_id": store_id,
            "slot_id": slot_id})["reservation"]

    def report_daily(self):
        return self.get("/api/reports/daily")["report"]


def demo(base="http://127.0.0.1:8000"):
    c = ChaXuClient(base)
    print("健康检查:", c.health())
    print("门店:", c.store())
    menu = c.menu()["products"]
    print("菜单前 3:", [(p["name"], p["price"]) for p in menu[:3]])
    order = c.create_order([{"sku": menu[0]["sku"], "qty": 1}])
    print("下单:", order["pickup_no"], order["amount"])
    print("支付:", c.pay(order["order_id"])["seq_no"])
    tasks = [t for t in c.kds() if t["order_id"] == order["order_id"]]
    c.finish_task(tasks[0]["task_id"])
    print("叫号:", c.call_next()["pickup_no"])
    print("取餐:", c.pickup(order["pickup_no"]))
    print("日报:", c.report_daily())


if __name__ == "__main__":
    import sys
    demo(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
