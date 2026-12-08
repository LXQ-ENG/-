"""生成演示数据：会员、优惠券、订单、评价、调拨单。

用法：
    python tools/seed_demo.py --orders 40 --days 3
    python tools/seed_demo.py --reset          # 先清空业务数据再生成
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import db  # noqa: E402
from core import audit, coupons, feedback, members, notify, reservations, stores  # noqa: E402

SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
GIVEN = "伟芳娜秀英敏静丽强磊洋艳勇军杰娟涛明超秀霞平刚桂英"
COMMENTS = [
    "味道不错，下次还来", "出餐很快", "甜度刚好，珍珠很Q", "包装有点漏",
    "等得有点久", "服务态度好", "性价比高", "冰太多了",
]


def phone_of(i):
    return "138%08d" % (i % 100000000)


def seed(reset=False, orders=30, days=3):
    db.init_db(force=reset)
    for mod in (members, coupons, feedback, stores, reservations, notify, audit):
        mod.init_schema()
    coupons.seed_templates()
    stores.init_schema()

    rnd = random.Random(20261207)
    created_members = []

    # 1) 会员
    for i in range(1, 13):
        phone = phone_of(1000 + i)
        if members.get_by_phone(phone):
            continue
        nick = SURNAMES[i % len(SURNAMES)] + GIVEN[i % len(GIVEN)]
        m = members.register(phone, nick)
        created_members.append(m)

    # 2) 分店库存
    for store_id in ("S01", "S02", "S03"):
        for mid, base in (("M01", 40), ("M02", 18), ("M03", 3), ("M04", 2),
                          ("M05", 1.5), ("M06", 2), ("M07", 3), ("M08", 1)):
            stores.set_stock(store_id, mid, base + rnd.randint(-1, 3))

    # 3) 订单
    conn = db.connect()
    made = 0
    try:
        products = [dict(r) for r in conn.execute(
            "SELECT sku,name,price FROM products").fetchall()]
        for n in range(orders):
            day_offset = n % days
            ts = time.localtime(time.time() - day_offset * 86400 -
                                rnd.randint(0, 8 * 3600))
            created = time.strftime("%Y-%m-%d %H:%M:%S", ts)
            member = rnd.choice(created_members) if created_members and rnd.random() < 0.7 else None
            items = rnd.sample(products, rnd.randint(1, 2))
            total = sum(p["price"] * 1 for p in items)
            pickup = "D%03d" % (n + 1)
            cur = conn.execute(
                "INSERT INTO orders(pickup_no,channel,status,amount,created_at,"
                "paid_at,done_at,member_id) VALUES(?,?,?,?,?,?,?,?)",
                (pickup, rnd.choice(["miniapp", "counter", "legacy"]),
                 rnd.choice(["DONE", "DONE", "READY", "MAKING"]), round(total, 2),
                 created, created,
                 created if rnd.random() < 0.8 else None,
                 member["member_id"] if member else None))
            oid = cur.lastrowid
            for p in items:
                conn.execute(
                    "INSERT INTO order_items(order_id,sku,qty,sugar,ice,toppings)"
                    " VALUES(?,?,?,?,?,?)",
                    (oid, p["sku"], 1, rnd.choice(["半糖", "三分糖", "全糖"]),
                     rnd.choice(["少冰", "正常冰", "热饮"]), ""))
            made += 1
        conn.commit()
    finally:
        conn.close()

    # 4) 优惠券与评价
    issued = 0
    for m in created_members[:8]:
        for tpl in ("CP-NEW5", "CP-90"):
            coupons.issue(tpl, m["member_id"])
            issued += 1
    rated = 0
    for m in created_members[:6]:
        try:
            feedback.create(rnd.randint(3, 5), store_id=rnd.choice(["S01", "S02"]),
                            member_id=m["member_id"],
                            tags=rnd.sample(["口味好", "出餐快", "服务好"], 2),
                            comment=rnd.choice(COMMENTS))
            rated += 1
        except feedback.FeedbackError:
            pass

    # 5) 调拨单、预约、通知
    t = stores.create_transfer("S01", "S02", "M01", 5, "演示调拨")
    stores.approve_transfer(t["transfer_id"], operator="manager")
    slots = reservations.make_slots("S01", time.strftime("%Y-%m-%d"))
    for m in created_members[:3]:
        avail = [s for s in reservations.availability("S01", time.strftime("%Y-%m-%d"))
                 if s["available"]]
        if avail:
            try:
                reservations.book(m["member_id"], "S01", avail[0]["slot_id"])
            except reservations.ReservationError:
                pass
    notify.notify_order_paid("D001", 32, 5)
    notify.dispatch()

    return {"orders": made, "members": len(created_members),
            "coupons": issued, "feedback": rated,
            "slots": slots, "transfer": t["transfer_id"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="茶序演示数据生成")
    ap.add_argument("--orders", type=int, default=30)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--reset", action="store_true", help="清空数据库后重建")
    args = ap.parse_args(argv)
    result = seed(reset=args.reset, orders=args.orders, days=args.days)
    print("演示数据生成完成：", result)
    print("启动服务：python app.py    打开 http://127.0.0.1:8000/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
