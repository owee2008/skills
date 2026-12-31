# TSE 云函数服务路由申请清单

由开发人员按实际环境填写。不了解的字段写“待确认”，不要猜测。`SecretId`、`SecretKey`、临时密钥、函数密钥都不填在此表；凭据由受限操作人员通过本机已授权身份使用。

## 推荐提交方式：附上函数 YAML

请开发人员优先提供云函数的 `serverless.yml` / `serverless.yaml`，并说明文件来自哪里：

- **云端下载**：注明下载日期、地域、函数名和命名空间。腾讯云 SCF VS Code 插件可在本地没有配置文件时从云端下载 `serverless.yaml`；请确认它确实对应目标函数。
- **代码仓库模板**：注明 Git 分支或提交。模板表达预期部署配置，不能直接当成线上当前状态。

上传前请脱敏任何 SecretId、SecretKey、Token、密码、签名密钥和敏感环境变量值。助手可以先分析 YAML 提取函数名、地域、函数类型、运行时、入口、超时及网络信息；环境变量只记录变量名。随后只追问 YAML 没提供的内容，通常包括 TSE GatewayId、路由 Host/Path/HTTP 方法、服务重试策略和验收请求。TSE 的 SCF 上游默认使用 `$DEFAULT`，无需开发人员填写；只有明确要求固定版本或其他别名时再提供覆盖值。

若 YAML 中含疑似凭据，助手不会复述其值；应先让开发人员脱敏后再继续。YAML 的分析本身不等于核实了云端现状，线上配置仍需通过只读查询回查。

## 1. 申请信息

| 字段 | 必填 | 填写内容 | 示例/说明 |
| --- | --- | --- | --- |
| 操作类型 | 是 | 新建 / 修改 | 当前支持 SCF 服务和路由；修改需提供现有路由 ID 或唯一名称 |
| 申请人/工单 | 是 |  | 用于追溯，不作为云 API 凭据 |
| 环境 | 是 | 开发 / 测试 / 生产 | 生产变更请附上线窗口或变更单 |
| 腾讯云地域 | 是 |  | `ap-guangzhou` |
| TSE GatewayId | 是 |  | `gateway-xxxxxxxx`，必须是已存在实例 |
| SCF 函数所在地域 | 是 |  | 若与网关不同，注明并先确认是否支持 |

## 2. SCF 服务配置

| 字段 | 必填 | 填写内容 | 示例/说明 |
| --- | --- | --- | --- |
| 网关服务名称 | 新建必填 |  | `orders-scf-service`；同一网关内避免重名 |
| 服务协议 | 是 | `http` / `https` | 必须与调用方式及网关监听配置匹配 |
| 服务超时（毫秒） | 默认 `5000` |  | 结合函数超时设置；不同值时填写覆盖值 |
| 重试次数 | 默认 `2` |  | 重试可能重复执行函数；不同值时填写覆盖值，并确认写操作可安全重试 |
| 服务 Path | 默认 `/` |  | 不同值时填写覆盖值；确认与路由 Path 的拼接/转发行为 |
| SCF 函数类型 | 是 | `event` / `web` | 与目标函数类型一致；Web 函数需确认 URL 已启用 |
| SCF Namespace | 是 |  | `default` |
| SCF 函数名 | 是 |  | `orders-api` |
| 函数版本/别名 | 否 |  | 默认自动使用 `$DEFAULT`；只有要固定已发布版本或其他别名时才填写覆盖值 |
| SCF CAM 鉴权 | 默认开启 | 开 / 关 | 默认开启；只有明确要关闭时填写覆盖值，并确认网关调用角色权限已配置 |
| Base64 编码 | 是 | 开 / 关 | 按函数请求体处理方式确认 |
| 响应集成 | 是 | 开 / 关 | 按函数返回格式确认 |
| Web 函数 URL 状态 | Web 函数必填 | 已启用 / 未启用 / 不适用 | 腾讯文档要求 Web 函数先开启函数 URL |

> `UpstreamType` 为 `Scf`。SCF 上游字段对应 TSE 服务的 `UpstreamInfo`，包括 `ScfType`、`ScfNamespace`、`ScfLambdaName`、`ScfLambdaQualifier`、`ScfCamAuthEnable`、`ScfIsBase64Encoded` 和 `ScfIsIntegratedResponse`。`ScfLambdaQualifier` 默认设为 `$DEFAULT`；该别名可配置流量指向，测试可能经过别名的流量路由落到不同函数版本。

## 3. 路由匹配与转发

| 字段 | 必填 | 填写内容 | 示例/说明 |
| --- | --- | --- | --- |
| 路由名称 | 否 |  | `orders-api-route`；实例内应唯一 |
| HTTP 方法 | 是 |  | `GET, POST`；不要用 `ANY`，除非确有需要 |
| 请求 Host | 默认不限 |  | 默认不限制 Host；需要指定域名时填写 |
| 请求 Path | 是 |  | `/api/orders`；默认精确匹配 |
| Path 匹配方式 | 默认精确匹配 |  | 新建路由默认精确；修改既有路由时保留现有方式 |
| 路由协议 | 默认 `https` |  | 需要其他协议时填写覆盖值 |
| StripPath | 默认 `true` |  | 是否转发时去掉已匹配路径前缀；不同值时填写覆盖值 |
| PreserveHost | 默认 `false` |  | 是否向函数保留客户端 Host；不同值时填写覆盖值 |
| HTTPS 重定向码 | 默认 `308` |  | 创建时使用该状态码将 HTTP 请求重定向到 HTTPS |
| 请求缓冲 | 默认开启 |  | `RequestBuffering=true`；不同值时填写覆盖值 |
| 响应缓冲 | 默认开启 |  | `ResponseBuffering=true`；不同值时填写覆盖值 |
| Header / Query 匹配 | 否 | 键、匹配值 | 逐项列出；无则写“无” |

> TSE 路由接口没有单独的 Path 匹配方式字段。默认精确匹配时，技能会在确认目标网关版本支持后，把逻辑路径 `/api/orders` 编码为 Kong 路径正则 `~/^/api/orders$`；Host 不限时不传 `Hosts`，协议传 `Protocols: ["https"]`。`HttpsRedirectStatusCode=308` 用于 HTTP 到 HTTPS 跳转，路由 Path 及其余默认值按上表发送。如果不能确认精确匹配编码在目标网关版本上生效，就停止创建，不降级成前缀匹配。

## 4. 修改现有路由时补充

- 现有路由 ID（优先）或唯一名称：
- 现有路由所属服务 ID/名称：
- 只需修改的字段及目标值：
- 是否调整关联 SCF 服务：是 / 否；若是，另填第 2 节目标配置：
- 期望保留的现有字段（或附上当前读回配置）：
- 若修改服务配置，现有服务 ID/名称及服务目标字段：

## 5. 验收信息

| 字段 | 填写内容 |
| --- | --- |
| 预期访问地址 | 例如 `https://api.example.com/api/orders` |
| 请求样例 | HTTP 方法、必要 Header、脱敏后的请求体；不要填生产密钥 |
| 测试是否安全 | 是否只读/无业务副作用；如果会写数据，说明测试数据和清理方式 |
| 预期状态码/响应特征 | 例如 `200`，响应包含脱敏示例 `{"ok":true}` |
| 鉴权凭据来源 | 无需鉴权 / 操作者本机批准的安全来源；不要把 Token 粘贴到申请表 |
| 失败时联系人员 |  | 

创建路由时，技能会将上述**单次测试请求**和路由变更一起展示。用户确认后，先回查配置，再发出一次请求并比对预期结果；不自动重试。没有安全测试样例、缺少鉴权凭据或目标地址无法确认时，只回查配置并报告未执行测试。修改路由时，除非本次明确确认测试，否则不发送请求。

### 完整示例（虚构值）

```yaml
operation: create
environment: test
region: ap-guangzhou
gateway_id: gateway-xxxxxxxx
service:
  name: orders-scf-service
  path: /
  protocol: https
  timeout_ms: 5000
  retries: 2
  upstream_type: Scf
  scf_type: "按函数信息确认"
  scf_namespace: default
  scf_function_name: orders-api
  scf_qualifier: "$DEFAULT"
  scf_cam_auth_enable: true
  scf_is_base64_encoded: false
  scf_is_integrated_response: false
route:
  name: orders-api-route
  methods: [GET, POST]
  host: any
  path: /api/orders
  path_match: exact
  protocols: [https]
  https_redirect_status_code: 308
  strip_path: true
  preserve_host: false
  request_buffering: true
  response_buffering: true
acceptance:
  url: https://api.example.com/api/orders
  expected_status: 200
```

示例值只展示字段形状，不是可直接执行的生产配置。SCF 类型值、调用授权和路径转发细节以目标函数及当前控制台/API 读回结果为准。
