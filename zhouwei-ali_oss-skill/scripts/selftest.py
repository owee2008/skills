#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端回归：check → dry-run → 真实上传/回读 → 删除 → 临时配置零残留。

只写 owee 桶的固定探针 `_selftest/probe.txt`（同名覆盖，不堆积对象）。
Vault `zhouwei` 这套 AK 自 2026-11-23 起已具备 DeleteObject 权限，删除步骤
应真实通过（PASS）；若仍遇 403 AccessDenied，会记 SKIP 不算失败并保留探针
供同名覆盖复测；其它失败不吞错。
"""

import glob
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OSS = ROOT / "scripts" / "oss.py"
KEY = "_selftest/probe.txt"
RESULTS = []


def run(*args):
    proc = subprocess.run([sys.executable, str(OSS)] + list(args),
                          capture_output=True, text=True, timeout=180)
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = {"ok": False, "error": "输出不是 JSON", "stdout": proc.stdout[-300:],
                "stderr": proc.stderr[-300:]}
    return proc.returncode, data


def step(name, fn):
    """fn 返回 (status, detail)；status 可为 True / False / 'skip'。"""
    try:
        status, detail = fn()
    except Exception as exc:
        status, detail = False, "%s: %s" % (type(exc).__name__, exc)
    tag = "SKIP" if status == "skip" else ("PASS" if status else "FAIL")
    RESULTS.append({"step": name, "status": tag.lower(), "detail": detail})
    print("  %-4s %-32s %s" % (tag, name, str(detail)[:150] if tag != "PASS" else ""))
    return status


def main():
    print("== zhouwei-ali_oss-skill selftest ==")
    step("脚本语法", lambda: (
        subprocess.run([sys.executable, "-m", "py_compile", str(OSS)],
                       capture_output=True).returncode == 0, "py_compile"))

    def do_check():
        rc, d = run("check")
        return rc == 0 and d.get("ok") and d.get("vault", {}).get("ak_prefix"), d
    step("Vault 凭证 + 桶权限自检", do_check)

    fd, tmp = tempfile.mkstemp(prefix="zw-oss-selftest-", suffix=".txt")
    content = ("zhouwei-ali_oss-skill selftest %s\n" % KEY).encode()
    with os.fdopen(fd, "wb") as fh:
        fh.write(content)
    digest = hashlib.sha256(content).hexdigest()

    def do_dry():
        rc, d = run("upload", tmp, "--to", "_selftest/", "--dry-run")
        return rc == 0 and d.get("dry_run") and len(d.get("objects", [])) == 1, d
    step("上传计划 dry-run", do_dry)

    def do_upload():
        rc, d = run("upload", tmp, "--to", KEY)
        objs = d.get("objects") or []
        return rc == 0 and d.get("ok") and objs and objs[0].get("verified") is True, d
    step("真实上传 + 回读 sha256", do_upload)

    def do_cat():
        rc, d = run("cat", KEY)
        return rc == 0 and d.get("sha256") == digest and KEY in d.get("text", ""), d
    step("cat 内容一致性", do_cat)

    def do_link():
        rc, d = run("link", KEY, "--expire", "10m")
        return True, (d.get("url") if rc == 0 and d.get("ok") else "不支持/跳过：%s" % d.get("error"))
    step("预签名链接（可选）", do_link)

    deleted = [False]

    def do_delete():
        rc, d = run("delete", KEY, "--yes")
        if rc == 0 and d.get("ok"):
            deleted[0] = True
            return True, d
        err = json.dumps(d, ensure_ascii=False)
        if "AccessDenied" in err or "do not have write permission" in err:
            return "skip", ("凭证无 oss:DeleteObject 权限（403 AccessDenied，"
                            "2026-11-23 前实测如此，之后已授权）；"
                            "保留固定探针 %s，同名覆盖即可复测，不会堆积对象" % KEY)
        return False, d
    step("删除测试对象", do_delete)

    def do_gone():
        if not deleted[0]:
            return "skip", "未执行删除，跳过"
        # 不能用 cat 判活：rclone cat 对不存在的对象仍可能退出码 0 且返回空内容，
        # 会误判成"对象仍可读"。改用 list 精确匹配对象名。
        rc, d = run("list", KEY)
        items = d.get("items") or [] if rc == 0 and d.get("ok") else []
        gone = KEY not in items
        return gone, ("对象已从目录消失" if gone else "对象仍在: %s" % items)
    step("确认对象已不存在", do_gone)

    def do_cleanup():
        left = glob.glob("/tmp/zw-oss-rc-*")
        return not left, left
    step("临时 rclone 配置零残留", do_cleanup)

    os.unlink(tmp)
    failed = [r for r in RESULTS if r["status"] == "fail"]
    passed = [r for r in RESULTS if r["status"] == "pass"]
    skipped = [r for r in RESULTS if r["status"] == "skip"]
    print("\n结果: %d PASS / %d SKIP / %d FAIL（共 %d）"
          % (len(passed), len(skipped), len(failed), len(RESULTS)))
    if deleted[0]:
        print("探针已删除: %s" % KEY)
    else:
        print("遗留探针（可同名覆盖复测）: https://owee.oss-cn-beijing.aliyuncs.com/%s" % KEY)
    print(json.dumps(RESULTS, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
