"""通过 GitHub REST API 推送当前提交（绕过 github.com 的 TLS 干扰）。

适用场景：`git push` 报 "Recv failure: Connection was reset"，但 api.github.com 可访问。

用法：
    set GITHUB_TOKEN=ghp_xxx
    python tools/push_api.py --owner LXQ-ENG --repo - --branch main

实现：把工作区中被 git 跟踪的文件逐个上传为 blob → 组装 tree → 创建 commit →
更新分支引用。全程只用 HTTPS API，不依赖 git 的 smart HTTP。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"


def token():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not tok:
        sys.exit("请先设置环境变量 GITHUB_TOKEN")
    return tok


def call(method, path, body=None, tok=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + (tok or token()),
        "Accept": "application/vnd.github+json",
        "User-Agent": "chaxu-push",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        return e.code, {"error": raw[:500]}


def git(*args):
    out = subprocess.run(["git"] + list(args), capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise RuntimeError("git %s 失败: %s" % (" ".join(args),
                                                (out.stderr or "")[:300]))
    return (out.stdout or "").strip()


def tracked_files():
    raw = git("-c", "core.quotepath=false", "ls-files", "-z")
    return [f for f in raw.split("\0") if f.strip()]


def is_binary(path):
    with open(path, "rb") as f:
        chunk = f.read(8000)
    return b"\0" in chunk


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--branch", default="main")
    ap.add_argument("--message", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip", default=".github/workflows/",
                    help="跳过的路径前缀，默认跳过 workflows（需 workflow 权限）")
    args = ap.parse_args(argv)

    tok = token()
    message = args.message or git("log", "-1", "--pretty=%B")
    base = "/repos/%s/%s" % (args.owner, args.repo)

    status, ref = call("GET", base + "/git/ref/heads/" + args.branch, tok=tok)
    parent_sha = ref.get("object", {}).get("sha") if status == 200 else None
    print("远端分支 %s: %s" % (args.branch, parent_sha or "（空仓库）"))

    files = [p for p in tracked_files()
             if not (args.skip and p.startswith(args.skip))]
    print("待上传文件数:", len(files))

    entries = []
    for i, path in enumerate(files, 1):
        if not os.path.exists(path):
            print("  跳过（本地缺失）:", path)
            continue
        if is_binary(path):
            content = base64.b64encode(open(path, "rb").read()).decode("ascii")
            body = {"content": content, "encoding": "base64"}
        else:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                body = {"content": f.read(), "encoding": "utf-8"}
        st, blob = call("POST", base + "/git/blobs", body, tok=tok)
        if st not in (200, 201):
            sys.exit("上传失败 %s: %s" % (path, blob))
        entries.append({"path": path, "mode": "100644", "type": "blob",
                        "sha": blob["sha"]})
        if i % 10 == 0 or i == len(files):
            print("  已上传 %d/%d" % (i, len(files)))

    if args.dry_run:
        print("dry-run：不创建 tree/commit")
        return 0

    st, tree = call("POST", base + "/git/trees",
                    {"tree": entries}, tok=tok)
    if st not in (200, 201):
        sys.exit("创建 tree 失败: %s" % tree)
    print("tree:", tree["sha"])

    commit_body = {"message": message, "tree": tree["sha"]}
    if parent_sha:
        commit_body["parents"] = [parent_sha]
    st, commit = call("POST", base + "/git/commits", commit_body, tok=tok)
    if st not in (200, 201):
        sys.exit("创建 commit 失败: %s" % commit)
    print("commit:", commit["sha"])

    if parent_sha:
        st, res = call("PATCH", base + "/git/refs/heads/" + args.branch,
                       {"sha": commit["sha"], "force": False}, tok=tok)
    else:
        st, res = call("POST", base + "/git/refs",
                       {"ref": "refs/heads/" + args.branch,
                        "sha": commit["sha"]}, tok=tok)
    if st not in (200, 201):
        sys.exit("更新分支失败: %s" % res)
    print("已更新 %s -> %s" % (args.branch, commit["sha"]))
    print("提交地址: https://github.com/%s/%s/commit/%s"
          % (args.owner, args.repo, commit["sha"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
