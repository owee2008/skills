---
name: zhouwei-ali-oss-skill
description: 操作周维本人的阿里云 OSS 桶 owee（北京 oss-cn-beijing），AccessKey 从本机 Vault KV v2 secret/data/aliyun/oss/zhouwei 运行时读取、不落盘。当用户要上传/归档文件到「我自己的 OSS」「owee 桶」、列出或读取/下载/删除该桶对象、生成预签名链接，或排查这台机器上阿里云 OSS 凭证与权限时使用。也适用于把每日工作复盘等产物归档到 OSS。不处理其他账号、其他桶或 fileServer 上传接口。安装目录名为 zhouwei-ali_oss-skill。
agent_created: true
---

# 周维个人 OSS 操作

只操作 `owee` 桶（北京地域）。凭证**只从 Vault 取**，通过临时 rclone 配置传给子进程，进程退出即删，AK 不会写入任何持久文件、命令参数或日志。

## 前置条件

- 本机 Vault 常驻 `http://127.0.0.1:8200`，`VAULT_TOKEN` 或 `~/.vault-token` 有效
- Vault 路径 `secret/data/aliyun/oss/zhouwei` 含 `AccessKey_ID` / `AccessKey_Secret`，且 AK 在阿里云侧有效
- 本机有 `rclone`（默认 `/opt/homebrew/bin/rclone`，可用 `ZW_OSS_RCLONE` 覆盖）

Vault 不可用、token 失效、AK 被轮换或删除时，脚本一律 `exit 2` 并拒绝操作，**不静默回退**到 rclone.conf 里的其它凭证。先跑 `check` 定位。

## 命令

统一入口 `python3 ~/.agents/skills/zhouwei-ali_oss-skill/scripts/oss.py <子命令>`，输出为 JSON。

| 目的 | 命令 |
|---|---|
| 自检凭证与桶权限 | `oss.py check` |
| 列对象 | `oss.py list report/daily-work-review/` 或加 `--dirs` / `-R` |
| 上传文件 | `oss.py upload /path/a.json /path/b.csv --to report/daily-work-review/2026-11-23/ --acl public-read` |
| 预览上传计划（不联网） | 同上加 `--dry-run` |
| 读对象内容 | `oss.py cat <key>` |
| 下载对象 | `oss.py download <key> /local/path` |
| 预签名临时链接 | `oss.py link <key> --expire 1h` |
| 拼公网 URL | `oss.py url <key>` |
| 删除对象 | `oss.py delete <key> --yes`（先 `--dry-run` 预览）。2026-11-23 起 `zw` 凭证已具备 `DeleteObject` 权限，可正常删除 |

`upload` 的 `--to` 以 `/` 结尾（或多文件）时视为目录前缀，对象名取本地文件名；单文件且 `--to` 不以 `/` 结尾时视作完整 key。上传后默认用 `rclone cat` 回读比对 sha256，`--no-verify` 可跳过。

## 关键约束

- **默认 `private`**。只有下游需要匿名读取时才显式 `--acl public-read`；私有对象用 `link` 生成限时 URL，`url` 给出的地址不能直接匿名打开。
- **删除必须 `--yes`**，且优先 `--dry-run` 预览。删除不可逆，不要批量删除用户未点名的对象。当前凭证已可删除（2026-11-23 起），但仍只删用户明确点名的对象，不要改用其它 AK 绕过。
- **对象名尽量用 ASCII**。中文文件名虽能上传，但按字面拼 URL 时下游容易解析失败；需要中文名时在上传前自行映射。
- 所有 rclone 调用强制 `--s3-no-check-bucket`：rclone 默认会擅自发 `CreateBucket`，对已有桶会报 409/403。
- 不要把 AK/SK 写进 `config.json`、命令参数、脚本或聊天回复；只展示前 8 位前缀用于辨识。
- 不要在命令里传 `--rclone-config` 指向持久文件；临时配置由脚本管理。

## 配置

`config.json` 为默认值；环境变量优先级更高：
`ZW_OSS_VAULT_ADDR` / `ZW_OSS_VAULT_PATH` / `ZW_OSS_BUCKET` / `ZW_OSS_ENDPOINT` / `ZW_OSS_ACL` / `ZW_OSS_REMOTE` / `ZW_OSS_RCLONE`，Vault 地址也可用 `VAULT_ADDR`。

改桶或换路径前先读 `references/credentials.md`：这台机器上有多套同主账号的 AK，只有 Vault `zhouwei` 这套是本人的，其它几套权限各不相同。

## 权限边界（2026-11-23 更新）

Vault `zhouwei` v2（RAM `user/zw`）对 `owee` 桶：

| 操作 | 结果 |
|---|---|
| `oss:ListObjects` / `GetObject` | 可用（`list` / `cat` / `download`） |
| `PutObject`（含同名覆盖、设 `public-read`） | 可用，上传后回读 sha256 一致，匿名 GET 200 |
| `DeleteObject` | **可用**（2026-11-23 用户补授权后实测：探针上传即删成功；此前为 403 `AccessDenied`） |

删除仍须先 `--dry-run` 预览、显式 `--yes`，只删用户点名的对象。同名覆盖可替代多数"更新"场景；确实要清理旧对象时直接用本 skill 的 `delete`，不必再借主账号或思源 `sync.s3` 凭证，也不要在本 skill 里塞入别的 AK。

## 与其它任务的关系

`daily-work-review` 技能自带 `scripts/upload_review_to_oss.py` 归档实现（同样走 Vault + owee 桶），**本技能独立，未改动那条链路**。要把每日归档切到本技能，改那条自动化里调用的脚本即可，不要在未验证前直接替换。

## 回归自检

`python3 ~/.agents/skills/zhouwei-ali_oss-skill/scripts/selftest.py`：跑 check、dry-run、真实上传/回读固定探针 `_selftest/probe.txt`、预签名链接、删除探针、确认对象消失、临时配置零残留检查。2026-11-23 补授权后应 **9 PASS / 0 SKIP / 0 FAIL**（此前删除与其后确认会记 SKIP）。探针每轮上传后即删、不堆积。改动脚本后必须重跑。

注意：`rclone cat` 对不存在的对象可能返回退出码 0 + 空内容，因此判断对象是否已删用 `list` 精确匹配对象名，不要用 `cat` 判活。
