"""本地 CI：一次跑完语法检查、单元测试、行数门槛与接口冒烟。

用法：
    python tools/ci_local.py            # 全量
    python tools/ci_local.py --quick    # 跳过接口冒烟
退出码：0 全部通过；1 有失败项。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(cmd, cwd=BASE, timeout=300):
    started = time.time()
    out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=timeout)
    return {"cmd": " ".join(cmd), "code": out.returncode,
            "elapsed": round(time.time() - started, 1),
            "stdout": (out.stdout or "")[-2000:],
            "stderr": (out.stderr or "")[-1000:]}


def step_compile():
    return run([PY, "-m", "compileall", "-q", "app.py", "db.py", "core",
                "devices", "edge", "legacy", "reports", "jobs", "tools"])


def step_tests():
    env = dict(os.environ, CHAXU_DB=os.path.join(BASE, "test_chaxu.db"))
    out = subprocess.run([PY, "-m", "unittest", "discover", "-s", "tests",
                          "-p", "test_*.py"], cwd=BASE, capture_output=True,
                         text=True, encoding="utf-8", errors="replace",
                         env=env, timeout=600)
    return {"code": out.returncode, "stdout": (out.stdout or "")[-800:],
            "stderr": (out.stderr or "")[-2000:]}


def step_loc(min_lines=10000):
    out = subprocess.run([PY, "tools/loc.py", "--min", str(min_lines)],
                         cwd=BASE, capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    return {"code": out.returncode, "stdout": (out.stdout or "")[-1200:]}


def step_smoke():
    """启动服务，访问几个关键接口后关闭。"""
    port = 8123
    proc = subprocess.Popen([PY, "app.py", "--port", str(port)], cwd=BASE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(30):
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:%d/api/health" % port, timeout=2) as r:
                    if json.loads(r.read())["ok"]:
                        break
            except Exception:
                time.sleep(0.5)
        checks = ["/api/health", "/api/menu", "/api/store", "/api/stores",
                  "/api/metrics", "/api/analytics/overview"]
        results = {}
        for path in checks:
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:%d%s" % (port, path), timeout=5) as r:
                    results[path] = json.loads(r.read()).get("ok")
            except Exception as exc:
                results[path] = repr(exc)
        ok = all(v is True for v in results.values())
        return {"code": 0 if ok else 1, "results": results}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--min-lines", type=int, default=10000)
    args = ap.parse_args(argv)

    report = {}
    print("== 1/4 语法检查 ==")
    r = step_compile()
    print("   ", "OK" if r["code"] == 0 else "FAIL", r["elapsed"], "s")
    report["compile"] = r

    print("== 2/4 单元与集成测试 ==")
    r = step_tests()
    tail = [ln for ln in (r["stderr"] or "").splitlines() if ln.startswith("Ran")]
    print("   ", "OK" if r["code"] == 0 else "FAIL", tail[-1] if tail else "")
    report["tests"] = r

    print("== 3/4 代码行数门槛 ==")
    r = step_loc(args.min_lines)
    print("   ", "OK" if r["code"] == 0 else "FAIL",
          [ln for ln in r["stdout"].splitlines() if "代码行数合计" in ln][:1])
    report["loc"] = r

    if not args.quick:
        print("== 4/4 接口冒烟 ==")
        r = step_smoke()
        print("   ", "OK" if r["code"] == 0 else "FAIL", r.get("results"))
        report["smoke"] = r

    failed = [k for k, v in report.items() if v.get("code") != 0]
    print("\n结果：", "全部通过" if not failed else "失败项 %s" % failed)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
