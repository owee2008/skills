---
name: tse-scf-route
description: "通过腾讯云 TSE 云原生 API 网关创建 SCF 服务与路由，查询、修改并按安全样例自动验证路由。"
---

# TSE 云函数服务路由

此技能当前只处理**已有 TSE 云原生 API 网关实例**中的 SCF 服务和 HTTP/HTTPS 路由。支持创建 SCF 服务及其路由、查询现状、修改服务或路由。不创建或删除网关实例、不部署或修改 SCF 函数、不设置证书或插件，也不执行业务代码发布。

新建 SCF 服务默认使用：Path `/`、CAM 鉴权开启（`ScfCamAuthEnable=true`）、服务超时 `5000` 毫秒、重试 `2` 次。申请中未提供覆盖值时直接应用这些默认项，并在变更预览中列明；用户明确给出其他值时按其值预览。提醒重试可能重复执行函数逻辑，尤其要确认写操作是否幂等。

新建路由默认使用 Path 精确匹配、协议 HTTPS、Host 不限、HTTPS 重定向码 `308`、`StripPath=true`、`PreserveHost=false`、请求/响应缓冲开启。此默认只用于新建；修改既有路由时保留当前规则，除非用户明确要求修改。TSE 路由 API 暴露 `Paths` 而不单独暴露匹配类型；按当前 Kong 路由语义，用 `~/^<正则转义后的路径>$` 表达整条路径精确匹配，例如逻辑路径 `/api/orders` 对应 `~/^/api/orders$`，字面量点号需转义（`/v1/a.b` 对应 `~/^/v1/a\.b$`）。预览同时显示逻辑路径和实际 `Paths` 值。HTTPS 设置为 `Protocols: ["https"]`；Host 不限时省略 `Hosts` 字段。执行前核对目标 TSE 网关版本支持该路径正则写法；若无法确认精确语义，不得退化成前缀匹配，停下说明原因。

## 操作边界

- 查询现有网关、服务和路由可以直接进行。创建或修改任何云端服务/路由前，先展示目标地域、网关、函数、路由匹配条件及变更内容，并在当前对话中取得用户对这次具体变更的明确确认。创建后的自动测试也必须把请求方法、目标地址、脱敏后的请求参数和预期结果放进预览，由确认覆盖。用户之前批准创建 skill 不等于批准云端变更。
- 只操作用户指定的 TSE 网关和 SCF 函数；不从相似名称推断目标。缺少必填数据、权限或网关状态不明确时先停在只读检查并列出缺项。
- 不请求或保存 SecretId、SecretKey、临时密钥、函数密钥等凭据。调用腾讯云 API 时使用操作者已配置且最小授权的 TCCLI/SDK 身份；禁止将凭据写入技能目录、表格、命令参数或日志。
- 先读回目标现状并检查同名服务、相同路由条件及路由所属服务，避免误覆盖。更新时仅提交用户确认过的字段。创建服务成功但创建路由失败时，不自动删除服务；报告已完成步骤和 RequestId，等待后续处理。
- 创建路由后先通过只读 API 回查服务与路由，再按已确认的测试样例自动发送一次 HTTP 请求并比对预期状态码/响应特征。不得自行编造会写入业务数据的请求体、重试请求或扩大测试范围；对生产路由，只有明确获准且标记为安全的样例才可执行。修改路由默认只做配置回查，除非用户的本次确认明确包含测试。
- 测试样例缺失、需要未提供的秘密凭据、目标不可达或无法判定安全性时，不执行请求；报告“配置已回查，端到端测试未执行”和原因。测试失败不自动回滚或继续修改；返回实际 HTTP 状态、脱敏后的响应摘要及验证结论。
- HTTP 请求可能触发函数业务逻辑或产生费用。凭据只从批准的安全本机来源读取，不放进聊天、命令行参数、技能文件或日志；请求/响应中的秘密和个人信息要脱敏。
- 测试请求设定有限的连接和总超时，只发送一次；不自动重试、不跟随重定向，除非测试预期明确要求。避免 verbose 输出，避免把用户提供的 URL、Header 或请求体拼接为可执行 shell 片段。

## 工作流程

1. **秘书式收集**：先请开发人员上传该函数的 YAML 配置（例如 `serverless.yml` / `serverless.yaml`）。检查文件来源：仓库部署模板，还是从云端下载的当前配置；两者不能混为一谈。先解析文件并整理已识别信息，再只询问文件中缺失或无法确定的字段。一次把相关缺项合并成简短问题，不让开发人员重复填写已能可靠提取的内容。开发人员不能提供 YAML 时，再使用 [开发申请清单](references/scf-route-request.md) 逐项收集。
2. 只提取网关接入所需信息，例如函数名、地域、函数类型、命名空间、运行时、处理入口和超时；环境变量只记录变量名，不复述变量值。TSE 的 SCF 上游 `ScfLambdaQualifier` 默认自动设置为 `$DEFAULT`，不把 `$LATEST` 当作默认值，也不为此追问；只有开发人员明确要求固定版本或其他别名时才覆盖。预览中说明 `$DEFAULT` 是可配置流量指向的别名。发现明文密钥或令牌时，不复制到回复或申请摘要，提醒先脱敏后再继续。
3. 向开发人员复述“从文件读到的值”“开发人员确认的值”和“尚未确认的值”，并让申请人确认解析摘要。YAML 是部署配置，不自动证明线上配置现状；只有明确来自云端下载且时间/函数身份匹配时，才把它标为云端导出配置，仍需通过只读查询确认网关现状。
4. 通过 TSE API 只读查询指定 GatewayId 的 SCF 服务和路由。核对服务名、函数 namespace/name/qualifier、路由 Path/Host/Method，以及路由 ID。发现歧义或冲突时不写入。
5. 将变更整理成简短预览。创建时预览服务配置和路由配置；修改时同时展示当前值与目标值。明确声明可能影响的入口 URL 和匹配范围。
6. 用户确认预览后，调用对应腾讯云 API。创建使用 `CreateCloudNativeAPIGatewayService`，成功读取 `ServiceId` 后再调用 `CreateCloudNativeAPIGatewayRoute`；修改服务使用 `ModifyCloudNativeAPIGatewayService`，修改路由使用 `ModifyCloudNativeAPIGatewayRoute`。不得把一次确认扩展到其他服务、路由或字段。
7. 用 `DescribeCloudNativeAPIGatewayServices`、`DescribeCloudNativeAPIGatewayRoutes` 或 `DescribeOneCloudNativeAPIGatewayService` 回查。新建路由且本次确认包含测试时，按清单中的单条安全请求执行一次端到端测试，比较预期状态码和响应特征；报告请求 ID、读回配置、测试结果或未执行原因。

使用 TCCLI 前先确认其安装、登录身份和 `tse` 命令可用；按腾讯云当前官方 API 文档核对参数结构。不要把 JSON 字符串拼成可能执行 shell 展开的命令；优先使用受控 JSON 文件/SDK 输入。TCCLI 不可用时说明阻塞点，不临时安装依赖或绕过鉴权。

## 权限建议

让云管理员为少数操作者配置独立 CAM 子用户/角色，并把 TSE 写权限限定到指定地域和 GatewayId。按实际能力只授予所需动作：`tse:DescribeCloudNativeAPIGatewayServices`、`tse:DescribeCloudNativeAPIGatewayRoutes`、`tse:DescribeOneCloudNativeAPIGatewayService`、`tse:CreateCloudNativeAPIGatewayService`、`tse:CreateCloudNativeAPIGatewayRoute`、`tse:ModifyCloudNativeAPIGatewayService`、`tse:ModifyCloudNativeAPIGatewayRoute`；不要使用全产品管理员策略。SCF 调用授权由网关与 SCF 的正式授权链路配置，不能通过把 SecretKey 交给技能解决。创建 TSE 网关实例的权限不属于本技能当前范围。实际动作名、资源级授权支持范围和 SCF 调用角色要求，以当前 CAM 文档及目标账号控制台为准。

## 官方 API 文档

- [创建云原生网关服务](https://cloud.tencent.com/document/api/1364/94851)
- [创建云原生网关路由](https://cloud.tencent.com/document/api/1364/94853)
- [修改云原生网关路由](https://intl.cloud.tencent.com/document/api/1290/79241)
- [查询云原生网关路由列表](https://cloud.tencent.com/document/api/1364/94842)
- [TSE CAM 权限说明](https://cloud.tencent.com/document/product/598/98187)
- [SCF 迁移至云原生 API 网关](https://cloud.tencent.com/document/product/628/105344)
- [SCF VS Code 插件从云端下载 YAML 配置](https://cloud.tencent.com/document/product/583/45432)
- [SCF Web 函数 YAML 配置](https://cloud.tencent.com/document/product/583/58183)
- [SCF 默认别名使用说明](https://cloud.tencent.com/document/product/583/36149)
- [Kong 路由 Path 匹配规则](https://developer.konghq.com/gateway/entities/route/)

每次云端变更前都重新核对官方文档的 API 版本、字段和地域支持情况。
