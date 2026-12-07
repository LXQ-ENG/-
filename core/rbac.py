"""RBAC 与登录：用户、角色、权限、HMAC 令牌。

角色与权限（权限用 "domain.action" 表示）：
    admin    : *                     （全部）
    manager  : order.* kds.* material.* report.* member.* coupon.* audit.read
    cashier  : order.read order.pay kds.finish coupon.redeem
    viewer   : report.read

令牌格式：base64url(payload_json) + "." + hex(hmac_sha256(secret, payload))
payload = {"uid":1,"name":"admin","role":"admin","exp":<ts>}
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time

ROLE_PERMISSIONS = {
    "admin": ["*"],
    "manager": ["order.*", "kds.*", "material.*", "report.*", "member.*",
                "coupon.*", "audit.read"],
    "cashier": ["order.read", "order.pay", "kds.finish", "coupon.redeem"],
    "viewer": ["report.read"],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    username     TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt         TEXT NOT NULL,
    role         TEXT NOT NULL,
    enabled      INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL,
    last_login   TEXT
);
"""


def db_path():
    return os.environ.get("CHAXU_DB", os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chaxu.db"))


def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def init_schema(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        if own:
            conn.close()


def _hash(password, salt, iterations=120000):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                               bytes.fromhex(salt), iterations).hex()


def secret():
    return os.environ.get("CHAXU_SECRET", "chaxu-demo-secret-please-change")


class AuthError(Exception):
    pass


def create_user(username, password, role, conn=None):
    if role not in ROLE_PERMISSIONS:
        raise AuthError("未知角色: %s" % role)
    if len(password or "") < 6:
        raise AuthError("密码至少 6 位")
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        if conn.execute("SELECT 1 FROM users WHERE username=?",
                        (username,)).fetchone():
            raise AuthError("用户名已存在")
        salt = secrets.token_hex(16)
        conn.execute(
            "INSERT INTO users(username,password_hash,salt,role,created_at)"
            " VALUES(?,?,?,?,?)",
            (username, _hash(password, salt), salt, role, now()))
        conn.commit()
        return {"username": username, "role": role}
    finally:
        if own:
            conn.close()


def seed_users(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        if conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]:
            return
        for name, pwd, role in [("admin", "admin123", "admin"),
                                ("manager", "manager123", "manager"),
                                ("cashier", "cashier123", "cashier"),
                                ("viewer", "viewer123", "viewer")]:
            salt = secrets.token_hex(16)
            conn.execute(
                "INSERT INTO users(username,password_hash,salt,role,created_at)"
                " VALUES(?,?,?,?,?)", (name, _hash(pwd, salt), salt, role, now()))
        conn.commit()
    finally:
        if own:
            conn.close()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def issue_token(user, ttl=8 * 3600):
    payload = {"uid": user["user_id"], "name": user["username"],
               "role": user["role"], "exp": int(time.time()) + ttl}
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    body = _b64(raw)
    sig = hmac.new(secret().encode(), body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig, payload


def verify_token(token):
    if not token or "." not in token:
        raise AuthError("令牌格式错误")
    body, sig = token.rsplit(".", 1)
    expect = hmac.new(secret().encode(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expect):
        raise AuthError("令牌签名无效")
    try:
        payload = json.loads(_unb64(body))
    except Exception:
        raise AuthError("令牌内容无法解析")
    if int(payload.get("exp", 0)) < time.time():
        raise AuthError("令牌已过期")
    return payload


def login(username, password, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        init_schema(conn)
        row = conn.execute("SELECT * FROM users WHERE username=? AND enabled=1",
                           (username,)).fetchone()
        if row is None:
            raise AuthError("用户名或密码错误")
        if not hmac.compare_digest(_hash(password, row["salt"]),
                                   row["password_hash"]):
            raise AuthError("用户名或密码错误")
        conn.execute("UPDATE users SET last_login=? WHERE user_id=?",
                     (now(), row["user_id"]))
        conn.commit()
        token, payload = issue_token(row)
        return {"token": token, "role": row["role"], "exp": payload["exp"]}
    finally:
        if own:
            conn.close()


def permissions_of(role):
    return ROLE_PERMISSIONS.get(role, [])


def has_permission(role, perm):
    perms = permissions_of(role)
    if "*" in perms:
        return True
    if perm in perms:
        return True
    domain = perm.split(".")[0]
    return (domain + ".*") in perms


def require(token, perm):
    payload = verify_token(token)
    if not has_permission(payload["role"], perm):
        raise AuthError("角色 %s 无权限执行 %s" % (payload["role"], perm))
    return payload


def list_users(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT user_id,username,role,enabled,last_login "
                            "FROM users ORDER BY user_id").fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()
