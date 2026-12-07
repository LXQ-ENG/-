"""把 bench.py 的输出整理成 Markdown 性能报告，便于放进文档/答辩材料。

用法：
    python tools/bench.py --requests 200 > bench.json
    python tools/report_bench.py bench.json --out doc/性能测试报告.md
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time


def verdict(result, p90_limit=500, error_limit=0.01):
    """按预设 SLA 给结论：通过 / 不通过 + 原因。"""
    reasons = []
    if (result.get("error_rate") or 0) > error_limit:
        reasons.append("错误率 %.2f%% 超过 %.0f%%" % (
            result["error_rate"] * 100, error_limit * 100))
    if (result.get("p90_ms") or 0) > p90_limit:
        reasons.append("P90 %.0f ms 超过 %d ms" % (result["p90_ms"], p90_limit))
    return ("通过" if not reasons else "不通过"), reasons


def to_markdown(result, meta=None):
    meta = meta or {}
    ok, reasons = verdict(result)
    lines = []
    lines.append("# 性能测试报告")
    lines.append("")
    lines.append("| 项目 | 值 |")
    lines.append("|---|---|")
    lines.append("| 生成时间 | %s |" % time.strftime("%Y-%m-%d %H:%M:%S"))
    if meta.get("target"):
        lines.append("| 被测地址 | %s |" % meta["target"])
    lines.append("| 场景 | %s |" % ("下单+支付（写）" if result.get("mode") == "write"
                                    else "菜单查询（读）"))
    lines.append("| 并发 | %s |" % result.get("concurrency"))
    lines.append("| 请求数 | %s |" % result.get("requests"))
    lines.append("| 结论 | **%s** |" % ok)
    lines.append("")
    lines.append("## 指标")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---|")
    rows = [
        ("成功 / 失败", "%s / %s" % (result.get("ok"), result.get("errors"))),
        ("错误率", "%.2f%%" % ((result.get("error_rate") or 0) * 100)),
        ("QPS", result.get("qps")),
        ("平均耗时", "%s ms" % result.get("avg_ms")),
        ("P50 / P90 / P99", "%s / %s / %s ms" % (result.get("p50_ms"),
                                                 result.get("p90_ms"),
                                                 result.get("p99_ms"))),
        ("最大耗时", "%s ms" % result.get("max_ms")),
        ("总耗时", "%s s" % result.get("wall_seconds")),
    ]
    for k, v in rows:
        lines.append("| %s | %s |" % (k, v))
    lines.append("")
    lines.append("## 判定依据")
    lines.append("")
    lines.append("- SLA：错误率 ≤ 1%，P90 ≤ 500 ms（写场景）")
    if reasons:
        for r in reasons:
            lines.append("- 未达标：%s" % r)
    else:
        lines.append("- 全部指标达标")
    lines.append("")
    lines.append("## 复现命令")
    lines.append("")
    lines.append("```bash")
    lines.append("python app.py &")
    lines.append("python tools/bench.py --concurrency %s --requests %s --mode %s"
                 % (result.get("concurrency"), result.get("requests"),
                    result.get("mode")))
    lines.append("```")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("json_file", nargs="?", help="bench.py 输出的 JSON 文件")
    ap.add_argument("--out", default=None)
    ap.add_argument("--target", default="http://127.0.0.1:8000")
    args = ap.parse_args(argv)

    if args.json_file:
        with open(args.json_file, encoding="utf-8") as f:
            result = json.load(f)
    else:
        result = json.load(sys.stdin)

    text = to_markdown(result, {"target": args.target})
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("报告已写入:", args.out)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
