# e 日志台账

## 项目概述

**项目类型**　Skill

**核心功能**　帮助团队安排台账任务，核对我的日志计划和实际工时。

**功能概述**　用户可以在对话中查询和维护需求、Bug、任务与版本。安排任务后，技能分别核对台账保存结果和我的日志计划。查询实际投入时，技能按执行记录的日期统计，并单独列出未关联的任务。

**能力清单**

- 查询指定人员在一段时间内的任务安排。
- 录入 Bug，转为需求时查重并核对双向关联。
- 按需求或 Bug 分配任务，核实模块、执行人、计划日期和预计工时。
- 查看我的日志中的计划状态、消耗工时、剩余工时及每日执行记录。
- 识别未关联计划的任务，按授权维护日志映射。
- 维护版本、评论、相关人和人员配置。

## 使用前提

使用支持本地技能的 Codex 或 WorkBuddy，以及带标准库的 Python 3。客户端需要能访问 e 日志台账服务。个人操作请使用自己的台账账号，代理操作使用管理员签发的令牌。日志映射维护等操作另需服务端授权。

## 安装与配置

首次安装方法见下方“部署”。已安装时进入公共目录，先检查现有身份。

```bash
cd "$HOME/.agents/skills/ty-skill-elog-ledger"
python3 scripts/elog.py request GET /api/auth/me
```

服务地址依次取自 `--base-url`、`ELOG_LEDGER_URL`、`~/.config/ty-elog-ledger/client.json` 和默认测试入口 `https://scfdata.tygps.com/tyi/elog-ledger/`。首次个人登录运行 `python3 scripts/elog.py login`，按提示输入账号和密码。已有可用会话时无需重新配置。

也可通过安全的环境配置注入 `ELOG_LEDGER_SESSION` 或 `ELOG_LEDGER_AGENT_TOKEN`，两者仅选其一。代理令牌不代表个人，不能用会话检查接口判定令牌是否有效。凭据保留在本机，不随技能分发。

## 使用方法

在对话中输入“用 ty-skill-elog-ledger 查我本周的任务和实际工时，列出未关联我的日志的任务”。也可在安装目录运行以下命令，将示例姓名和编号替换为实际值。

```bash
python3 scripts/elog.py list tasks --where owner=示例姓名 --limit 500
python3 scripts/elog.py list modules
python3 scripts/elog.py list staff --where name=示例姓名
python3 scripts/elog.py request GET /api/tasks/T001/mylog-detail
```

计划安排按日期区间重叠筛选，实际工时按执行人和执行日期统计。未关联或回读失败时标记为未知，不能按零小时计算。任务创建会尝试推送我的日志计划，计划推送成功也不能证明每日工时已填报。

写入先用 `--dry-run` 检查目标；任何写入前必须先把最终完整方案逐项列给用户并获明确确认，确认后使用 `--apply --plan-confirmed`（未带 `--plan-confirmed` 的写入会被客户端直接拒绝）。写后回读台账、修改历史和相关计划。旧任务的批量状态变更与删除可能联动禅道，详见 [接口参考](references/api.md)。

## 部署

本技能在客户端执行，无需部署服务器。以下命令适用于 macOS 首次安装，在包含发布标签的技能仓库根目录运行。已有安装时先核对链接、备份本地改动并保留 WorkBuddy 的 `_user_meta.json`。

```bash
set -e
dest="$HOME/.agents/skills/ty-skill-elog-ledger"
mkdir -p "$HOME/.agents/skills" "$HOME/.codex/skills" "$HOME/.workbuddy/skills"
mkdir "$dest"
git archive ty-skill-elog-ledger/v1.0.0:ty-skill-elog-ledger | tar -x -C "$dest"
for app in .codex .workbuddy; do
  link="$HOME/$app/skills/ty-skill-elog-ledger"
  test ! -e "$link" && test ! -L "$link" || exit 1
  ln -s "$dest" "$link"
done
cd "$dest"
python3 -B -m unittest discover -s scripts
python3 scripts/elog.py list tasks --limit 1
```

在两个客户端分别打开新会话，调用技能查询同一条可访问任务，核对编号和状态。升级只需更新公共目录，并重新验证两个入口。

## 版本与发布记录

| 日期 | 版本 | 项目 Git 标签 | 发布内容 |
|---|---|---|---|
| 2026-12-18 | 1.0.0 | `ty-skill-elog-ledger/v1.0.0` | 首次纳入公共技能版本管理。合并两端的 Bug 录入与转需求规则，接入我的日志计划核对、执行记录查询和映射检查，新增模块及人员筛选。 |

标签标识源码提交，客户端安装和服务端部署单独核实。后续发布在干净的项目目录运行 `bump-my-version show current_version`，核对基线后运行 `bump-my-version bump patch --dry-run` 预演。按变更范围选择 major、minor 或 patch，先同步技能元数据和发布记录、验证并提交，再运行对应的正式打标命令。配置仅创建本地标签。
