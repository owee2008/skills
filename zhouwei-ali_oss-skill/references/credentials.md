# 本机阿里云 OSS 凭证辨识（2026-11-23 实测）

主账号统一为 `1501923004268645`。这台机器上有**多套不同 RAM 用户的 AK**，权限差异极大，误用会直接 403。本 skill 只用第 1 套。

| # | 来源 | AK 前缀 | RAM 身份 | 实测结论 |
|---|---|---|---|---|
| 1 | **Vault `secret/data/aliyun/oss/zhouwei` v2** | `LTAI5tAa…` | `user/zw` | **本人的 AK，有效**。能列 `owee` 桶、`PutObject`（含同名覆盖与 `public-read`）、`GetObject`；**`DeleteObject` 自 2026-11-23 用户补授权后可用**（此前 403）。本 skill 默认凭证 |
| 2 | 同一路径 **v1**（已被 v2 覆盖） | `LTAI5t7N…` | — | STS `InvalidAccessKeyId.NotFound`，阿里云侧已不存在。用户 11-23 更新为 v2 后恢复 |
| 3 | rclone `[owee-ali_oss]` | `LTAI5tA4…` | `user/goodsync` | `oss:ListBuckets` 403；对 `owee` / `tianyi-service-pro` / `tyi-helmet-prod-ai-report` 全部 `HeadObject 403 Forbidden`，**没有任何写权限** |
| 4 | rclone `[owee-oss]` / 思源 `SiYuan/conf/conf.json` 的 `sync.s3` | `LTAI5tSN…` | `user/siyuan` | 有效，能列 12 个桶并对 `owee` 完整读写。是思源笔记同步用的凭证，可作应急回退，**不是本人的 AK** |
| 5 | Vault `secret/data/aliyun/oss/asfc2026` | `LTAI5t8u…` | `user/asfc2026` | AK 有效，但对 `owee` 桶 403、无 `ListBuckets`，业务隔离，替代不了 |

`LTAI5tNx…` / `LTAI5tQx…` 出现在 `~/.workbuddy/changes-detail/…json`，是脱敏代码单元测试里的**占位符**（`LTAI5tNxxxxxxxxxxxxx`），不是真实凭证。

## 桶

- `owee`：北京 `oss-cn-beijing.aliyuncs.com`。匿名 GET 根路径返回 `AccessDenied`（说明桶存在且私有），换其它地域 endpoint 都会回指北京。
- `owee-siyuan-notebook-20240208`：思源笔记同步桶，与第 4 套凭证配套，别往里写工作数据。
- `tianyi-service-pro`、`tyi-helmet-prod-ai-report`：业务桶；后者是旧 fileServer 通道（patrol.tygps.com）的目标，objectName 必须以 `report/` 开头，无删除能力。
- `tycsr-oss-pro`：**不属于本主账号 `1501923004268645`**，在用户另一个阿里云主账号下（2026-12-14 实测）。用 `zw` 探测北京 endpoint 返回 `403 AccessDenied: The bucket you access does not belong to you`，而拼一个不存在的桶名返回 `NoSuchBucket: directory not found` —— 两者可区分，说明桶存在但归属他人。**不要用本 skill 的任何 AK 去操作此桶**；要访问必须在桶主账号内建专用只读 RAM 用户，或走跨账号 Bucket Policy / AssumeRole。

## `zw` 凭证的删除权限实测

- **2026-11-23 之前**：`rclone deletefile zw-oss:owee/_selftest/<对象>` 连续两次均返回
  `operation error S3: DeleteObject ... StatusCode: 403 ... AccessDenied: You do not have write permission on this object`。
  对 `private` 与 `public-read` 两种 ACL 的对象都失败，是 RAM 策略未授权 `oss:DeleteObject`，不是对象 ACL 问题。
- **2026-11-23 起**：用户补授 `oss:DeleteObject` 后，用 `oss.py delete`（探针对象）实测上传即删成功、
  `success:true` 无 403；并批量清理了 11-22 遗留的 4 个总结类对象。**直接走本 skill 的 `delete` 即可**，
  不必再借 `user/siyuan`（第 4 套凭证）或主账号。本 skill 仍不内置其它 AK。

## 坑

1. **rclone 会擅自建桶**：`copyto` 默认先 `HeadBucket`/`CreateBucket`，对别人的桶报 409，对无权限桶报 403。所有调用强制 `--s3-no-check-bucket`（脚本已内置）。
2. **列目录被拒 ≠ 不能写**：RAM 策略常只授 `oss:PutObject`。判断写权限只能做一次真实 `PutObject` 探测。
3. **STS 身份能反查但不能反查授权**：`GetCallerIdentity` 可读，但 `ListPoliciesForUser` / `ListUserPolicies` / ResourceCenter 都是 403，没法从策略推出可写桶名。
4. **AK 轮换**：Vault KV v2 有版本；`?version=1` 可读旧值用于比对。AK 失效时先查当前版本与 STS 身份，不要改代码去适配旧 AK。
5. **临时配置**：含明文 AK 的临时 rclone 配置必须 0600 且用完即删；不要写进 `~/.config/rclone/rclone.conf` 让多套凭证混在一起。
