#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""周维个人阿里云 OSS 操作 CLI（凭证来自 Vault，AK 不落盘）。

设计约束
  - AccessKey 只在内存中：运行时从 Vault KV v2 读取，写入 0600 临时 rclone 配置，
    经 RCLONE_CONFIG 环境变量传给子进程，进程退出自动删除。
  - 不使用 oss2 / ossutil / 明文 AK 参数；不静默回退到别的凭证。
  - 所有 rclone 调用强制 --s3-no-check-bucket，避免 rclone 擅自发 CreateBucket。
  - 输出一律 JSON，便于 Agent 解析；任何情况下不打印 AK/SK/Secret。

退出码
  0 成功  1 操作失败  2 凭证/配置不可用（Vault 未开、token 失效、AK 无效等）
"""

import argparse
import atexit
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config.json"
DEFAULTS = {
    "vault_addr": "http://127.0.0.1:8200",
    "vault_path": "secret/data/aliyun/oss/zhouwei",
    "bucket": "owee",
    "endpoint": "oss-cn-beijing.aliyuncs.com",
    "acl": "private",
    "remote": "zw-oss",
    "rclone": None,
}
ENV_MAP = {
    "vault_addr": ("ZW_OSS_VAULT_ADDR", "VAULT_ADDR"),
    "vault_path": ("ZW_OSS_VAULT_PATH",),
    "bucket": ("ZW_OSS_BUCKET",),
    "endpoint": ("ZW_OSS_ENDPOINT",),
    "acl": ("ZW_OSS_ACL",),
    "remote": ("ZW_OSS_REMOTE",),
    "rclone": ("ZW_OSS_RCLONE",),
}
_TEMP_FILES = []


class OssError(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def log(msg):
    print(msg, file=sys.stderr)


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.is_file():
        try:
            user = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            cfg.update({k: v for k, v in user.items() if not k.startswith("_") and v is not None})
        except (ValueError, OSError) as exc:
            raise OssError("config.json 读取失败: %s" % exc, 2)
    for key, names in ENV_MAP.items():
        for name in names:
            if os.environ.get(name):
                cfg[key] = os.environ[name]
                break
    return cfg


def find_rclone(cfg):
    candidates = [cfg.get("rclone"), shutil.which("rclone"),
                  "/opt/homebrew/bin/rclone", "/usr/local/bin/rclone"]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    raise OssError("找不到 rclone，用 ZW_OSS_RCLONE 指定绝对路径", 2)


def _pct(s):
    return urllib.parse.quote(str(s), safe="").replace("+", "%20").replace("*", "%2A").replace("%7E", "~")


def sts_identity(ak, sk, timeout=8):
    """可选：调 STS GetCallerIdentity 拿 RAM 身份；失败返回 None，不阻断主流程。"""
    params = {
        "Action": "GetCallerIdentity", "Version": "2015-04-01", "Format": "JSON",
        "AccessKeyId": ak, "SignatureMethod": "HMAC-SHA1", "SignatureVersion": "1.0",
        "SignatureNonce": uuid.uuid4().hex,
        "Timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    canon = "&".join("%s=%s" % (_pct(k), _pct(v)) for k, v in sorted(params.items()))
    string_to_sign = "GET&%2F&" + _pct(canon)
    sig = base64.b64encode(hmac.new((sk + "&").encode(), string_to_sign.encode(),
                                    hashlib.sha1).digest()).decode()
    url = "https://sts.aliyuncs.com/?" + canon + "&Signature=" + _pct(sig)
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as resp:
            return json.load(resp)
    except Exception:
        return None


def vault_credentials(cfg, timeout=8):
    token = os.environ.get("VAULT_TOKEN")
    if not token:
        p = Path.home() / ".vault-token"
        if p.is_file():
            token = p.read_text(encoding="utf-8").strip()
    if not token:
        raise OssError("缺 Vault token：设 VAULT_TOKEN 或写 ~/.vault-token", 2)
    url = cfg["vault_addr"].rstrip("/") + "/v1/" + cfg["vault_path"].lstrip("/")
    req = urllib.request.Request(url, headers={"X-Vault-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        raise OssError("Vault HTTP %s @ %s: %s" %
                       (exc.code, cfg["vault_path"], exc.read()[:160].decode("utf-8", "replace")), 2)
    except (OSError, ValueError) as exc:
        raise OssError("Vault 读取失败 @ %s: %s" % (cfg["vault_path"], exc), 2)
    data = (payload.get("data") or {}).get("data")
    if not isinstance(data, dict) or not data:
        raise OssError("Vault 路径 %s 不是 KV v2 data 格式或为空" % cfg["vault_path"], 2)

    def pick(*names):
        for n in names:
            for k, v in data.items():
                if k.lower().replace("_", "") == n.lower().replace("_", "") and v:
                    return str(v)
        return None

    ak = pick("AccessKey_ID", "access_key_id", "AccessKeyID", "ID", "ak")
    sk = pick("AccessKey_Secret", "secret_access_key", "AccessKeySecret", "SECRET", "sk")
    if not ak or not sk:
        raise OssError("secret 缺 AK/SK 字段，实际字段: %s" % sorted(data), 2)
    meta = (payload.get("data") or {}).get("metadata") or {}
    info = {"vault_addr": cfg["vault_addr"], "vault_path": cfg["vault_path"],
            "version": meta.get("version"), "fields": sorted(data),
            "ak_prefix": ak[:8] + "…"}
    return ak, sk, info


def make_temp_config(cfg, ak, sk):
    fd, path = tempfile.mkstemp(prefix="zw-oss-rc-", suffix=".conf")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("[%s]\n" % cfg["remote"])
            fh.write("type = s3\nprovider = Alibaba\n")
            fh.write("access_key_id = %s\nsecret_access_key = %s\n" % (ak, sk))
            fh.write("endpoint = %s\nacl = %s\nstorage_class = STANDARD\n"
                     % (cfg["endpoint"], cfg["acl"] or "private"))
        os.chmod(path, 0o600)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    _TEMP_FILES.append(path)
    atexit.register(_cleanup)
    return path


def _cleanup():
    for p in _TEMP_FILES:
        try:
            if os.path.isfile(p):
                os.unlink(p)
        except OSError:
            pass


def env_for(cfg_path):
    return dict(os.environ, RCLONE_CONFIG=cfg_path)


def run(rclone, argv, env, timeout=120, binary=False):
    cmd = [rclone] + argv + ["--s3-no-check-bucket"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout,
                              env=env, text=not binary)
    except subprocess.TimeoutExpired as exc:
        raise OssError("rclone 超时 (%ss): %s" % (timeout, " ".join(argv[:3])))
    except OSError as exc:
        raise OssError("rclone 执行失败: %s" % exc)


def spec(cfg, key):
    return "%s:%s/%s" % (cfg["remote"], cfg["bucket"], key.lstrip("/"))


def out(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def cmd_check(args, cfg, rclone):
    ak, sk, info = vault_credentials(cfg)
    cfg_path = make_temp_config(cfg, ak, sk)
    env = env_for(cfg_path)
    probe = run(rclone, ["lsd", "%s:%s" % (cfg["remote"], cfg["bucket"])], env, timeout=30)
    listable = probe.returncode == 0
    identity = sts_identity(ak, sk)
    arn = None
    if isinstance(identity, dict):
        arn = identity.get("Arn") or (identity.get("data") or {}).get("Arn")
    result = {"ok": True, "action": "check", "vault": info, "sts_arn": arn,
              "bucket": cfg["bucket"], "endpoint": cfg["endpoint"],
              "bucket_listable": listable,
              "probe_error": (" | ".join((probe.stderr or "").strip().splitlines()[-2:])[:300]
                              if not listable else None),
              "note": "lsd 失败只说明无 oss:ListObjects 或桶不属于该凭证，不等于不能 PutObject",
              "temp_config_cleaned_on_exit": True}
    return out(result)


def cmd_list(args, cfg, rclone, env):
    target = "%s:%s/%s" % (cfg["remote"], cfg["bucket"], args.prefix.lstrip("/"))
    argv = ["lsd" if args.dirs else "lsf", target]
    if args.recursive and not args.dirs:
        argv.insert(1, "-R")
    proc = run(rclone, argv, env, timeout=args.timeout)
    if proc.returncode != 0:
        raise OssError("列目录失败: %s" % " | ".join((proc.stderr or "").strip().splitlines()[-3:])[:400])
    items = [x for x in (proc.stdout or "").splitlines() if x.strip()]
    return out({"ok": True, "action": "list", "bucket": cfg["bucket"],
                "prefix": args.prefix, "count": len(items), "items": items})


def cmd_upload(args, cfg, rclone, env):
    plan = []
    for local in args.files:
        p = Path(local).expanduser()
        if not p.is_file():
            raise OssError("文件不存在: %s" % p)
        key = (args.to.rstrip("/") + "/" + p.name) if args.to.endswith("/") or len(args.files) > 1 else args.to
        plan.append({"local": str(p), "key": key.lstrip("/"), "size_bytes": p.stat().st_size,
                     "sha256": sha256_bytes(p.read_bytes())})
    if args.dry_run:
        return out({"ok": True, "action": "upload", "dry_run": True, "acl": args.acl or cfg["acl"],
                    "bucket": cfg["bucket"], "objects": plan})
    results = []
    for item in plan:
        dst = spec(cfg, item["key"])
        argv = ["copyto", item["local"], dst, "--no-traverse"]
        if (args.acl or cfg["acl"]):
            argv += ["--s3-acl", args.acl or cfg["acl"]]
        proc = run(rclone, argv, env, timeout=args.timeout)
        if proc.returncode != 0:
            results.append({**item, "success": False,
                            "error": " | ".join((proc.stderr or "").strip().splitlines()[-3:])[:400]})
            continue
        verified = None
        if not args.no_verify:
            back = run(rclone, ["cat", dst], env, timeout=args.timeout, binary=True)
            body = back.stdout if isinstance(back.stdout, bytes) else (back.stdout or "").encode()
            verified = back.returncode == 0 and sha256_bytes(body) == item["sha256"]
        results.append({**item, "success": True, "verified": verified,
                        "url": "https://%s.%s/%s" % (cfg["bucket"], cfg["endpoint"], item["key"])})
    ok = all(x.get("success") for x in results)
    return out({"ok": ok, "action": "upload", "acl": args.acl or cfg["acl"],
                "bucket": cfg["bucket"], "objects": results}, 0 if ok else 1)


def cmd_cat(args, cfg, rclone, env):
    proc = run(rclone, ["cat", spec(cfg, args.key)], env, timeout=args.timeout, binary=True)
    if proc.returncode != 0:
        raise OssError("读取对象失败: %s" % (proc.stderr or b"").decode("utf-8", "replace")[-300:])
    body = proc.stdout or b""
    payload = {"ok": True, "action": "cat", "key": args.key, "size_bytes": len(body),
               "sha256": sha256_bytes(body)}
    try:
        payload["text"] = body.decode("utf-8")
    except UnicodeDecodeError:
        payload["base64"] = base64.b64encode(body).decode()
    return out(payload)


def cmd_download(args, cfg, rclone, env):
    if args.dry_run:
        return out({"ok": True, "action": "download", "dry_run": True,
                    "key": args.key, "local": args.local})
    dest = Path(args.local).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = run(rclone, ["copyto", spec(cfg, args.key), str(dest), "--no-traverse"], env,
               timeout=args.timeout)
    if proc.returncode != 0:
        raise OssError("下载失败: %s" % " | ".join((proc.stderr or "").strip().splitlines()[-3:])[:400])
    data = dest.read_bytes()
    return out({"ok": True, "action": "download", "key": args.key, "local": str(dest),
                "size_bytes": len(data), "sha256": sha256_bytes(data)})


def cmd_delete(args, cfg, rclone, env):
    if args.dry_run:
        return out({"ok": True, "action": "delete", "dry_run": True, "keys": args.keys})
    if not args.yes:
        raise OssError("删除是不可逆操作，必须显式加 --yes（或先用 --dry-run 预览）")
    results = []
    for key in args.keys:
        proc = run(rclone, ["deletefile", spec(cfg, key)], env, timeout=args.timeout)
        ok = proc.returncode == 0
        results.append({"key": key, "success": ok,
                        "error": None if ok else " | ".join((proc.stderr or "").strip().splitlines()[-2:])[:300]})
    return out({"ok": all(x["success"] for x in results), "action": "delete",
                "bucket": cfg["bucket"], "objects": results},
               0 if all(x["success"] for x in results) else 1)


def cmd_link(args, cfg, rclone, env):
    argv = ["link", spec(cfg, args.key)]
    if args.expire:
        argv += ["--expire", args.expire]
    proc = run(rclone, argv, env, timeout=args.timeout)
    if proc.returncode != 0:
        raise OssError("生成预签名链接失败: %s" %
                       " | ".join((proc.stderr or "").strip().splitlines()[-3:])[:400])
    return out({"ok": True, "action": "link", "key": args.key,
                "expire": args.expire, "url": (proc.stdout or "").strip()})


def cmd_url(args, cfg, rclone, env):
    return out({"ok": True, "action": "url", "key": args.key,
                "url": "https://%s.%s/%s" % (cfg["bucket"], cfg["endpoint"], args.key.lstrip("/")),
                "anonymous_readable": (args.acl or cfg["acl"]) == "public-read",
                "note": "对象为 private 时该 URL 不能匿名读取，改用 link 生成预签名链接"})


def build_parser():
    ap = argparse.ArgumentParser(description="周维个人阿里云 OSS 操作（Vault 凭证，AK 不落盘）")
    ap.add_argument("--timeout", type=int, default=120, help="rclone 单次调用超时秒数")
    sub = ap.add_subparsers(dest="action", required=True)

    sub.add_parser("check", help="只读自检 Vault 凭证、RAM 身份与桶权限").set_defaults(fn=cmd_check)

    p = sub.add_parser("list", help="列出桶内对象")
    p.add_argument("prefix", nargs="?", default="", help="对象前缀")
    p.add_argument("--dirs", action="store_true", help="只列目录")
    p.add_argument("-R", "--recursive", action="store_true", help="递归列出")
    p.set_defaults(fn=cmd_list, needs_vault=True)

    p = sub.add_parser("upload", help="上传本地文件")
    p.add_argument("files", nargs="+", help="本地文件路径（可多个）")
    p.add_argument("--to", required=True, help="目标 key；以 / 结尾视为目录前缀")
    p.add_argument("--acl", choices=("private", "public-read"), help="覆盖默认 ACL")
    p.add_argument("--dry-run", action="store_true", help="只显示计划，不读 Vault、不上传")
    p.add_argument("--no-verify", action="store_true", help="跳过上传后的 cat 回读 sha256 校验")
    p.set_defaults(fn=cmd_upload, needs_vault=True)

    p = sub.add_parser("cat", help="读取对象内容")
    p.add_argument("key")
    p.set_defaults(fn=cmd_cat, needs_vault=True)

    p = sub.add_parser("download", help="下载对象到本地")
    p.add_argument("key")
    p.add_argument("local")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_download, needs_vault=True)

    p = sub.add_parser("delete", help="删除对象（不可逆）")
    p.add_argument("keys", nargs="+")
    p.add_argument("--yes", action="store_true", help="确认执行删除")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_delete, needs_vault=True)

    p = sub.add_parser("link", help="生成预签名临时访问链接")
    p.add_argument("key")
    p.add_argument("--expire", default="1h", help="有效期，如 1h / 30m")
    p.set_defaults(fn=cmd_link, needs_vault=True)

    p = sub.add_parser("url", help="拼接对象的公网 URL（不联网）")
    p.add_argument("key")
    p.add_argument("--acl", choices=("private", "public-read"))
    p.set_defaults(fn=cmd_url, needs_vault=False)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        cfg = load_config()
        rclone = find_rclone(cfg)
        if args.action == "check":
            return cmd_check(args, cfg, rclone)
        if args.action == "url":
            return cmd_url(args, cfg, None, None)
        if getattr(args, "dry_run", False):
            fn = args.fn
            return fn(args, cfg, None, None)
        ak, sk, info = vault_credentials(cfg)
        cfg_path = make_temp_config(cfg, ak, sk)
        env = env_for(cfg_path)
        log("[info] Vault %s v%s，AK %s，临时配置退出即删"
            % (info["vault_path"], info["version"], info["ak_prefix"]))
        return args.fn(args, cfg, rclone, env)
    except OssError as exc:
        return out({"ok": False, "action": args.action, "error": str(exc)}, exc.code)
    except Exception as exc:  # 兜底，绝不把堆栈里的凭证带出去
        return out({"ok": False, "action": args.action,
                    "error": "%s: %s" % (type(exc).__name__, str(exc)[:300])}, 1)
    finally:
        _cleanup()


if __name__ == "__main__":
    sys.exit(main())
