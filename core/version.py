"""版本信息与变更记录：供 /api/health 与运维台展示，避免"这跑的是哪版"扯皮。"""
from __future__ import annotations

import os
import platform
import sys
import time

VERSION = "2.5.0"
CODENAME = "茶序 · 制作队列"
RELEASE_DATE = "2026-12-07"

FEATURES = [
    "扫码点单与在线支付（模拟）",
    "制作队列与叫号/取餐核销",
    "库存按配方扣减与安全库存预警",
    "设备网关（叫号屏/打印机/制茶机）",
    "边缘离线队列与冲突消解",
    "旧 POS 导入与对账",
    "会员/积分/优惠券",
    "多门店与跨店调拨",
    "预约自提与时段容量",
    "报表 ETL 与经营分析",
    "通知模板与发送队列",
    "限流、指标、审计、健康检查",
]

CHANGELOG = [
    ("2.5.0", "2026-12-07", "新增分析/导出/备份/压测报告、深度健康检查、错误码测试"),
    ("2.4.0", "2026-12-07", "下单用券与积分联动、预约与门店前端、限流与指标"),
    ("2.3.0", "2026-12-07", "通知服务、多门店调拨、预约自提"),
    ("2.2.0", "2026-12-07", "支付对账、运维台/会员中心、Docker 与 CI"),
    ("2.1.0", "2026-12-07", "会员、优惠券、RBAC、审计、报表 ETL"),
    ("2.0.0", "2026-12-07", "设备网关、边缘同步、遗留 POS 适配"),
    ("1.0.0", "2026-12-04", "首个可运行原型：点单/支付/工单/叫号/看板"),
]


def info():
    """返回运行时版本信息（不抛出异常，供健康检查使用）。"""
    return {
        "version": VERSION,
        "codename": CODENAME,
        "release_date": RELEASE_DATE,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "pid": os.getpid(),
        "cwd": os.getcwd(),
        "features": len(FEATURES),
        "now": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def changelog(limit=5):
    return [{"version": v, "date": d, "note": n} for v, d, n in CHANGELOG[:limit]]


def compare(a, b):
    """比较语义化版本号：a<b 返回 -1，相等 0，a>b 返回 1。"""
    def parts(v):
        return [int(x) for x in v.split(".") if x.isdigit()]
    pa, pb = parts(a), parts(b)
    for i in range(3):
        x = pa[i] if i < len(pa) else 0
        y = pb[i] if i < len(pb) else 0
        if x != y:
            return -1 if x < y else 1
    return 0
