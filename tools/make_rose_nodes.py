# -*- coding: utf-8 -*-
"""部署图的“类图版”兜底：用类 + <<node>> 构造型画节点，兼容性最好。

Rose 7.6 对 Petal 里的 ProcessorView（部署图节点视图）兼容性差，部分版本打开是空白。
这里改用已经验证可正常显示的类图模板：把节点画成带 <<node>> 构造型的类，
部署在节点上的构件作为属性列出，节点之间的连接用关联表示。
"""
from __future__ import annotations

import os

import make_rose as m

OUT_NAME = "茶序-部署图(类图版).mdl"

NODE_CLASSES = [
    {"name": "<<node>> 顾客手机", "x": 80, "y": 80, "w": 300,
     "attrs": [("部署内容", "H5 / 小程序", "Public")],
     "ops": []},
    {"name": "<<node>> 云服务器", "x": 560, "y": 80, "w": 340,
     "attrs": [("构件", "chaxu-api", "Public"),
               ("构件", "chaxu-gateway", "Public"),
               ("端口", "8000 / 9100", "Public")],
     "ops": []},
    {"name": "<<node>> 数据卷", "x": 980, "y": 80, "w": 320,
     "attrs": [("内容", "SQLite 数据库", "Public"),
               ("内容", "每日备份", "Public")],
     "ops": []},
    {"name": "<<node>> 门店网关", "x": 560, "y": 360, "w": 340,
     "attrs": [("职责", "本地缓存", "Public"),
               ("职责", "断网续传", "Public")],
     "ops": []},
    {"name": "<<node>> 门店设备", "x": 980, "y": 360, "w": 340,
     "attrs": [("设备", "后厨 KDS", "Public"),
               ("设备", "叫号显示屏", "Public"),
               ("设备", "小票打印机", "Public")],
     "ops": []},
]

NODE_LINKS = [
    ("<<node>> 顾客手机", "<<node>> 云服务器", "1", "1", "HTTPS"),
    ("<<node>> 云服务器", "<<node>> 数据卷", "1", "1", "读写"),
    ("<<node>> 云服务器", "<<node>> 门店网关", "1", "1", "下发指令"),
    ("<<node>> 门店网关", "<<node>> 门店设备", "1", "1..*", "局域网"),
]


def main():
    target = m.build("class", {"CLASSES": NODE_CLASSES, "LINKS": NODE_LINKS},
                     OUT_NAME)
    t = open(target, "rb").read().decode("gbk")
    print("校验：")
    for kw in ["ClassView", "AssociationView", "<<node>> 云服务器", "门店设备"]:
        print("  %-18s %d" % (kw, t.count(kw)))
    depth = 0
    for ch in t:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
    print("  括号平衡深度:", depth)
    print("  输出:", target, os.path.getsize(target), "B")


if __name__ == "__main__":
    main()
