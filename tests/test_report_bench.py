"""性能报告生成器测试。"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ.setdefault("CHAXU_DB", os.path.join(BASE, "test_chaxu.db"))

from tools import report_bench  # noqa: E402

SAMPLE = {
    "mode": "write", "concurrency": 10, "requests": 200, "ok": 200,
    "errors": 0, "error_rate": 0.0, "wall_seconds": 12.5, "qps": 16.0,
    "avg_ms": 320.5, "p50_ms": 280.0, "p90_ms": 460.0, "p99_ms": 610.0,
    "max_ms": 720.0,
}

BAD = dict(SAMPLE, errors=20, error_rate=0.1, p90_ms=900.0)


class VerdictTest(unittest.TestCase):
    def test_01_pass(self):
        ok, reasons = report_bench.verdict(SAMPLE)
        self.assertEqual(ok, "通过")
        self.assertEqual(reasons, [])

    def test_02_error_rate_fail(self):
        ok, reasons = report_bench.verdict(BAD)
        self.assertEqual(ok, "不通过")
        self.assertTrue(any("错误率" in r for r in reasons))
        self.assertTrue(any("P90" in r for r in reasons))

    def test_03_custom_limits(self):
        ok, _ = report_bench.verdict(SAMPLE, p90_limit=1000, error_limit=0.2)
        self.assertEqual(ok, "通过")

    def test_04_missing_fields(self):
        ok, reasons = report_bench.verdict({})
        self.assertEqual(ok, "通过")          # 无数据不误判


class MarkdownTest(unittest.TestCase):
    def test_01_contains_sections(self):
        md = report_bench.to_markdown(SAMPLE, {"target": "http://x"})
        self.assertIn("# 性能测试报告", md)
        self.assertIn("## 指标", md)
        self.assertIn("## 判定依据", md)
        self.assertIn("http://x", md)
        self.assertIn("下单+支付", md)

    def test_02_read_scenario(self):
        md = report_bench.to_markdown(dict(SAMPLE, mode="read"))
        self.assertIn("菜单查询", md)

    def test_03_failure_reasons_listed(self):
        md = report_bench.to_markdown(BAD)
        self.assertIn("未达标", md)

    def test_04_cli_writes_file(self):
        path = os.path.join(BASE, "_bench_test.json")
        out = os.path.join(BASE, "_bench_report.md")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(SAMPLE, f)
        try:
            report_bench.main([path, "--out", out])
            self.assertTrue(os.path.exists(out))
            content = open(out, encoding="utf-8").read()
            self.assertIn("P90", content)
        finally:
            for p in (path, out):
                if os.path.exists(p):
                    os.remove(p)

    def test_05_cli_stdout(self):
        path = os.path.join(BASE, "_bench2.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(SAMPLE, f)
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                report_bench.main([path])
            self.assertIn("性能测试报告", buf.getvalue())
        finally:
            if os.path.exists(path):
                os.remove(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
