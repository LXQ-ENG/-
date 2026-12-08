"""令牌桶限流：按 key（IP / 会员 / 设备）限制单位时间请求数。

用法：
    from core.ratelimit import limiter
    if not limiter.allow("ip:127.0.0.1", cost=1):
        raise ApiError("请求过于频繁，请稍后再试", 429)

默认：每个 key 每分钟 120 次，桶容量 20（允许短时突发）。
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict


class TokenBucket:
    __slots__ = ("capacity", "rate", "tokens", "updated")

    def __init__(self, capacity, rate):
        self.capacity = float(capacity)
        self.rate = float(rate)      # 每秒补充
        self.tokens = float(capacity)
        self.updated = time.monotonic()

    def take(self, cost=1.0, now=None):
        now = now if now is not None else time.monotonic()
        elapsed = max(0.0, now - self.updated)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.updated = now
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False

    def wait_seconds(self, cost=1.0):
        if self.tokens >= cost:
            return 0.0
        return round((cost - self.tokens) / self.rate, 2)


class Limiter:
    def __init__(self, capacity=20, per_minute=120):
        self.capacity = capacity
        self.rate = per_minute / 60.0
        self._buckets = {}
        self._lock = threading.Lock()
        self._hits = defaultdict(int)      # 统计被拒绝次数
        self._allowed = defaultdict(int)

    def _bucket(self, key):
        b = self._buckets.get(key)
        if b is None:
            b = TokenBucket(self.capacity, self.rate)
            self._buckets[key] = b
        return b

    def allow(self, key, cost=1.0):
        with self._lock:
            ok = self._bucket(key).take(cost)
            if ok:
                self._allowed[key] += 1
            else:
                self._hits[key] += 1
            return ok

    def retry_after(self, key, cost=1.0):
        with self._lock:
            return self._bucket(key).wait_seconds(cost)

    def snapshot(self):
        with self._lock:
            return {"keys": len(self._buckets),
                    "rejected": dict(self._hits),
                    "allowed_total": sum(self._allowed.values())}

    def reset(self, key=None):
        with self._lock:
            if key is None:
                self._buckets.clear()
                self._hits.clear()
                self._allowed.clear()
            else:
                self._buckets.pop(key, None)
                self._hits.pop(key, None)
                self._allowed.pop(key, None)


limiter = Limiter()

# 分级：下单/支付写操作更严格
# 默认阈值放宽，便于演示与压测；生产可下调
WRITE_LIMIT = Limiter(capacity=50, per_minute=600)
READ_LIMIT = Limiter(capacity=200, per_minute=2400)


def check(kind, key, cost=1.0):
    """kind: write / read。返回 (ok, retry_after)。"""
    lim = WRITE_LIMIT if kind == "write" else READ_LIMIT
    if lim.allow(key, cost):
        return True, 0.0
    return False, lim.retry_after(key, cost)
