# -*- coding: utf-8 -*-
"""静态质量分析：规模、注释、复杂度、重复、坏味道（口径参照 SonarQube）。

用法：
    python tools/analyze_quality.py                # 输出 Markdown 表格
    python tools/analyze_quality.py --json out.json
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", "doc", "docs", "backups", "exports",
             "_tmp", "node_modules", ".idea", ".vscode"}
TARGETS = ["app.py", "db.py", "core", "devices", "edge", "legacy", "reports",
           "jobs", "tools"]


def iter_py_files():
    for target in TARGETS:
        path = os.path.join(BASE, target)
        if os.path.isfile(path):
            yield path
            continue
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in sorted(files):
                if name.endswith(".py"):
                    yield os.path.join(root, name)


def complexity_of(node):
    """近似 McCabe 圈复杂度：1 + 判定节点数。"""
    score = 1
    for child in ast.walk(node):
        if isinstance(child, (ast.If, ast.For, ast.While, ast.Try,
                              ast.With, ast.Assert, ast.IfExp)):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            score += 1 + len(child.ifs)
        elif isinstance(child, ast.ExceptHandler):
            score += 1
    return score


def normalize(body_text):
    """去掉空白与注释，用于重复检测。"""
    lines = []
    for line in body_text.splitlines():
        s = line.split("#", 1)[0].strip()
        if s:
            lines.append(re.sub(r"\s+", "", s))
    return "".join(lines)


def analyze_file(path):
    with io.open(path, encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()
    total = len(lines)
    blank = sum(1 for ln in lines if not ln.strip())
    comment = sum(1 for ln in lines if ln.strip().startswith("#"))
    long_lines = sum(1 for ln in lines if len(ln) > 100)
    todos = len(re.findall(r"\b(TODO|FIXME|XXX)\b", text))
    bare_except = 0
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return {"file": os.path.relpath(path, BASE), "error": str(exc)}

    classes, functions = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node)
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            bare_except += 1

    comps = [complexity_of(fn) for fn in functions]
    func_lens = []
    for fn in functions:
        end = getattr(fn, "end_lineno", fn.lineno)
        func_lens.append(end - fn.lineno + 1)

    # docstring 行数
    doc_lines = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            ds = ast.get_docstring(node, clean=False)
            if ds:
                doc_lines += ds.count("\n") + 1

    dup_bodies = {}
    for fn in functions:
        end = getattr(fn, "end_lineno", fn.lineno)
        body = "\n".join(lines[fn.lineno:end])
        if len(body.splitlines()) < 6:
            continue
        key = hashlib.md5(normalize(body).encode("utf-8")).hexdigest()
        dup_bodies.setdefault(key, []).append(
            "%s:%d" % (os.path.basename(path), fn.lineno))

    return {
        "file": os.path.relpath(path, BASE).replace("\\", "/"),
        "total": total, "blank": blank, "comment": comment,
        "doc_lines": doc_lines,
        "code": total - blank - comment,
        "classes": len(classes), "functions": len(functions),
        "avg_func_len": round(sum(func_lens) / len(func_lens), 1) if func_lens else 0,
        "max_complexity": max(comps) if comps else 0,
        "avg_complexity": round(sum(comps) / len(comps), 2) if comps else 0,
        "long_lines": long_lines, "bare_except": bare_except, "todos": todos,
        "dups": [v for v in dup_bodies.values() if len(v) > 1],
    }


def summarize(rows):
    keys = ["total", "blank", "comment", "doc_lines", "code", "classes",
            "functions", "long_lines", "bare_except", "todos"]
    total = {k: sum(r.get(k, 0) for r in rows) for k in keys}
    total["files"] = len(rows)
    comps = [r["max_complexity"] for r in rows if r.get("max_complexity")]
    total["max_complexity"] = max(comps) if comps else 0
    total["dups"] = sum(len(r.get("dups", [])) for r in rows)
    total["comment_rate"] = round(
        (total["comment"] + total["doc_lines"]) / max(1, total["total"]) * 100, 1)
    return total


def by_package(rows):
    agg = {}
    for r in rows:
        top = r["file"].split("/")[0] if "/" in r["file"] else "(根目录)"
        a = agg.setdefault(top, {"files": 0, "code": 0, "classes": 0,
                                 "functions": 0, "comment": 0, "doc": 0,
                                 "max_complexity": 0})
        a["files"] += 1
        a["code"] += r["code"]
        a["classes"] += r["classes"]
        a["functions"] += r["functions"]
        a["comment"] += r["comment"]
        a["doc"] += r["doc_lines"]
        a["max_complexity"] = max(a["max_complexity"], r["max_complexity"])
    return agg


def to_markdown(total, pkg, worst):
    out = []
    out.append("| 指标 | 数值 |")
    out.append("|---|---|")
    out.append("| Python 文件数 | %d |" % total["files"])
    out.append("| 总行数 | %d |" % total["total"])
    out.append("| 代码行 | %d |" % total["code"])
    out.append("| 注释行 | %d |" % total["comment"])
    out.append("| 文档字符串行 | %d |" % total["doc_lines"])
    out.append("| 注释率 | %.1f%% |" % total["comment_rate"])
    out.append("| 类数量 | %d |" % total["classes"])
    out.append("| 函数/方法数 | %d |" % total["functions"])
    out.append("| 最大圈复杂度 | %d |" % total["max_complexity"])
    out.append("| 超长行（>100 字符） | %d |" % total["long_lines"])
    out.append("| 裸 except | %d |" % total["bare_except"])
    out.append("| TODO/FIXME | %d |" % total["todos"])
    out.append("| 重复函数组 | %d |" % total["dups"])
    out.append("")
    out.append("| 包/目录 | 文件 | 代码行 | 类 | 函数 | 最大复杂度 |")
    out.append("|---|---|---|---|---|---|")
    for name, a in sorted(pkg.items(), key=lambda kv: -kv[1]["code"]):
        out.append("| %s | %d | %d | %d | %d | %d |"
                   % (name, a["files"], a["code"], a["classes"], a["functions"],
                      a["max_complexity"]))
    out.append("")
    out.append("| 复杂度最高的函数 | 文件:行 | 复杂度 |")
    out.append("|---|---|---|")
    for w in worst[:8]:
        out.append("| %s | %s | %d |" % (w["name"], w["where"], w["cc"]))
    return "\n".join(out)


def top_complex(rows, limit=8):
    with io.open(os.devnull, "w"):
        pass
    result = []
    for r in rows:
        path = os.path.join(BASE, r["file"])
        if not os.path.exists(path):
            continue
        text = io.open(path, encoding="utf-8").read()
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                result.append({"name": node.name,
                               "where": "%s:%d" % (r["file"], node.lineno),
                               "cc": complexity_of(node)})
    result.sort(key=lambda x: -x["cc"])
    return result[:limit]


def main(argv=None):
    ap = argparse.ArgumentParser(description="茶序代码静态质量分析")
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    rows = [analyze_file(p) for p in iter_py_files()]
    rows = [r for r in rows if "error" not in r]
    total = summarize(rows)
    pkg = by_package(rows)
    worst = top_complex(rows)

    print(to_markdown(total, pkg, worst))
    if args.json:
        with io.open(args.json, "w", encoding="utf-8") as f:
            json.dump({"total": total, "packages": pkg, "worst": worst,
                       "files": rows}, f, ensure_ascii=False, indent=2)
        print("\nJSON 已写入:", args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
