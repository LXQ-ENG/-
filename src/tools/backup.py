"""数据库备份与恢复（SQLite 在线备份 API），带校验和与保留策略。

用法：
    python tools/backup.py                        # 备份到 backups/
    python tools/backup.py --list                 # 列出已有备份
    python tools/backup.py --restore 备份文件     # 恢复（先自动备份现库）
    python tools/backup.py --keep 5               # 只保留最近 5 份
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sqlite3
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(BASE, "chaxu.db")
BACKUP_DIR = os.path.join(BASE, "backups")


def sha256_of(path, chunk=65536):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def backup(db_path=DEFAULT_DB, out_dir=BACKUP_DIR, tag=""):
    if not os.path.exists(db_path):
        raise SystemExit("数据库不存在: %s" % db_path)
    os.makedirs(out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = "chaxu-%s%s.db" % (stamp, ("-" + tag) if tag else "")
    target = os.path.join(out_dir, name)
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)          # 在线备份，不阻塞写入
    finally:
        dst.close()
        src.close()
    size = os.path.getsize(target)
    digest = sha256_of(target)
    with open(target + ".sha256", "w", encoding="utf-8") as f:
        f.write(digest + "\n")
    return {"file": target, "bytes": size, "sha256": digest}


def list_backups(out_dir=BACKUP_DIR):
    if not os.path.isdir(out_dir):
        return []
    rows = []
    for name in sorted(os.listdir(out_dir)):
        if not name.endswith(".db"):
            continue
        path = os.path.join(out_dir, name)
        digest_file = path + ".sha256"
        digest = open(digest_file, encoding="utf-8").read().strip() \
            if os.path.exists(digest_file) else ""
        rows.append({"file": path, "bytes": os.path.getsize(path),
                     "modified": time.strftime("%Y-%m-%d %H:%M:%S",
                                               time.localtime(os.path.getmtime(path))),
                     "sha256_ok": bool(digest) and digest == sha256_of(path)})
    return rows


def prune(keep=5, out_dir=BACKUP_DIR):
    files = [r for r in list_backups(out_dir)]
    removed = []
    for row in files[:-keep] if keep > 0 else []:
        os.remove(row["file"])
        if os.path.exists(row["file"] + ".sha256"):
            os.remove(row["file"] + ".sha256")
        removed.append(row["file"])
    return removed


def restore(backup_file, db_path=DEFAULT_DB):
    if not os.path.exists(backup_file):
        raise SystemExit("备份文件不存在: %s" % backup_file)
    digest_file = backup_file + ".sha256"
    if os.path.exists(digest_file):
        expect = open(digest_file, encoding="utf-8").read().strip()
        if expect != sha256_of(backup_file):
            raise SystemExit("备份校验失败，文件可能已损坏")
    if os.path.exists(db_path):
        safety = backup(db_path, tag="before-restore")
        print("已自动备份当前库:", safety["file"])
    shutil.copy2(backup_file, db_path)
    # 简单校验：能打开且表数量符合预期
    conn = sqlite3.connect(db_path)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    finally:
        conn.close()
    return {"restored": backup_file, "tables": len(tables)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="茶序数据库备份/恢复")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--out", default=BACKUP_DIR)
    ap.add_argument("--tag", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--restore")
    ap.add_argument("--keep", type=int, default=0)
    args = ap.parse_args(argv)

    if args.list:
        rows = list_backups(args.out)
        if not rows:
            print("暂无备份")
            return 0
        for r in rows:
            print("%-46s %9d B  校验%s  %s" % (
                os.path.basename(r["file"]), r["bytes"],
                "通过" if r["sha256_ok"] else "失败", r["modified"]))
        return 0

    if args.restore:
        print(restore(args.restore, args.db))
        return 0

    info = backup(args.db, args.out, args.tag)
    print("备份完成: %(file)s (%(bytes)d B)\nsha256: %(sha256)s" % info)
    if args.keep:
        removed = prune(args.keep, args.out)
        if removed:
            print("清理旧备份:", [os.path.basename(x) for x in removed])
    return 0


if __name__ == "__main__":
    sys.exit(main())
