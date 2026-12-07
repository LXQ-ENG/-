"""统计仓库有效代码行数（供 CI 与课程"规模性"验收使用）。

口径：
    计入 *.py *.js *.html *.css *.sql *.sh *.bat *.yml *.yaml（含文档 *.md 单独列出）
    排除 .git/、__pycache__/、*.db、doc/ 下的二进制与文档附件。

用法：
    python tools/loc.py            # 打印明细与合计
    python tools/loc.py --min 10000  # 低于阈值时退出码 1（CI 用）
"""
from __future__ import annotations

import argparse
import os
import sys

EXTS = {".py", ".js", ".html", ".css", ".sql", ".sh", ".bat", ".yml", ".yaml"}
DOC_EXT = {".md", ".txt"}
SKIP_DIRS = {".git", "__pycache__", ".idea", ".vscode", "node_modules", "doc"}


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = os.path.join(dirpath, name)
            ext = os.path.splitext(name)[1].lower()
            if ext in EXTS or ext in DOC_EXT:
                yield path, ext


def count_lines(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    ap.add_argument("--min", type=int, default=0, help="总行数阈值，低于则失败")
    args = ap.parse_args(argv)

    code_total = doc_total = 0
    per_ext = {}
    rows = []
    for path, ext in iter_files(args.root):
        n = count_lines(path)
        rel = os.path.relpath(path, args.root).replace("\\", "/")
        if ext in DOC_EXT:
            doc_total += n
        else:
            code_total += n
            per_ext[ext] = per_ext.get(ext, 0) + n
        rows.append((n, rel))

    rows.sort(reverse=True)
    print("== 文件行数（前 30）==")
    for n, rel in rows[:30]:
        print("%7d  %s" % (n, rel))
    print("\n== 按扩展名 ==")
    for ext, n in sorted(per_ext.items(), key=lambda x: -x[1]):
        print("%7d  %s" % (n, ext))
    print("\n代码行数合计: %d" % code_total)
    print("文档行数合计: %d" % doc_total)
    print("总计: %d" % (code_total + doc_total))

    if args.min and code_total < args.min:
        print("\n[FAIL] 代码行数 %d 低于阈值 %d" % (code_total, args.min))
        return 1
    if args.min:
        print("\n[OK] 代码行数 %d ≥ 阈值 %d" % (code_total, args.min))
    return 0


if __name__ == "__main__":
    sys.exit(main())
