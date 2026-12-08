# -*- coding: utf-8 -*-
"""重新生成部署图模型：清空旧包/构件，图名改为“部署图”。"""
from __future__ import annotations

import os

import make_rose as m

OUT_NAME = "茶序-部署图_v2.mdl"


def main():
    target = m.build("deploy", {
        "NODES": m.DEPLOY_NODES,
        "NODE_LINKS": m.DEPLOY_LINKS,
        "PACKAGES": [],
        "COMPONENTS": [],
        "COMP_LINKS": [],
    }, OUT_NAME)
    raw = open(target, "rb").read().decode("gbk")
    raw = raw.replace('(object Process_Diagram "Deployment View"',
                      '(object Process_Diagram "部署图"')
    raw = raw.replace('title "Deployment View"', 'title "部署图"')
    open(target, "wb").write(raw.encode("gbk"))

    t = open(target, "rb").read().decode("gbk")
    print("校验：")
    for kw in ["ProcessorView", "ConnectionView", "Package", "Component",
               "部署图", "云服务器", "门店网关", "顾客手机"]:
        print("  %-16s %d" % (kw, t.count(kw)))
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
