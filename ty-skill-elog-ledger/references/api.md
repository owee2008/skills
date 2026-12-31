# e 日志台账 API 操作参考

2026-12-18 核对线上 common.js、任务及需求/Bug 详情页、日志对账页和只读 API。写入行为依据仓库 main 793f070 的 server.js 与 mylog-client.js，未在线试写。线上菜单权限与仓库有差异，按当前接口鉴权处理。路径均相对服务根路径，保留网关前缀。成功通常返回 JSON；错误为 `{error,code?}`。后端普通集合没有单项 GET、分页或 owner/status 筛选，先 GET 全量再本地筛选。

## 查询和业务字段

| 目标 | 请求 | 返回/要点 |
|---|---|---|
| 需求 | GET /api/requirements | 数组；id,title,desc,manager,module,platformRaw,priority,reporter,status,people,related 等 |
| Bug | GET /api/bugs | 数组；id,title,desc,reporter,manager,owner,status,priority 等 |
| 任务 | GET /api/tasks | 数组；主键 taskId，名称 desc；reqId 可指需求或 Bug；owner,plat,platList,type,planStart,planEnd,planHours,actualStart,actualEnd,actualHours,status |
| 版本 | GET /api/versions | 数组，id,version,status,plannedDate,reqIds,items 等；不是旧版 releases |
| 人员 | GET /api/people | 对象，people 数组，name,roles,group 等 |
| 别名 | GET /api/aliases | {map,doc}；将简称归一成真实姓名 |
| 通用配置/节点 | GET /api/config；GET /api/lines | 状态/平台/节点配置，按实际结构使用 |
| 历史 | GET /api/changelog?target=T001 | {entries,maxSeq,count}；还支持 type,act,since,until,fromTs,toTs,limit；since 是 seq 下界，时间参数为毫秒 |
| 模块 | GET /api/modules | items 数组，id、name、group、note；父条目 module 使用名称 |
| 日志人员 | GET /api/mylog/staff-list | staff 数组，name、perId。服务端按姓名去重并缓存，同名有疑问先核实身份 |
| 日志详情 | GET /api/tasks/:id/mylog-detail | mylogId、sync、plan、executions、queriedMylogId 或 note |

## 需求、Bug、版本和模块

- POST /api/requirements 由服务端分配编号。必填 title、reporter、端（非空 plats 数组或 platformRaw）、对应项目 `project`（如「我的日志」；漏传直接 400「缺少必填项：对应项目」，2026-12-31 实测）。PUT 涉及这些字段时校验合并后的记录。
- POST /api/requirements/batch 用于采集多条需求，传 {source,requirements:[{title,sourceKey,...}]}。每条至少有 title，按真实 sourceKey 或精确标题去重，核对 created、skipped 与输入行数。不要借此绕过普通表单校验。
- 需求方案用 PUT /api/requirements/:id，网页保存 planContent、planFormat（html）、planAttachments、planProvided、planAt、planBy。保留已有附件，核对实际正文，时间与操作人可能不单记历史。
- POST /api/bugs 提交 title 等业务字段，省略 id 自动分配 BUG-编号。遇 409 先重新查询。POST /api/versions 仍需明确 id。
- POST /api/modules 传 {"name":"示例模块","group":"","note":""}，重名会冲突。PUT 或 DELETE /api/modules/:id 用模块编号。新增、改名或删除前核实授权和现有引用。
- 四张业务表编辑用 PUT /api/{requirements,bugs,tasks,versions}/:id，只发改动字段，数组整体替换。DELETE 同路径物理删除，任务另见下方。旧 items、fill、releases 不用于此流程。

## 新增 Bug 与转需求

以下八项是录入约定。网页和接口可能允许更少字段。明确指定的值优先，缺少负责人或执行人时一次问清，不能互相代填。

| 项目 | 处理 |
|---|---|
| title | 据反馈概括一句话标题 |
| desc | 写清触发场景、实际现象、期望行为 |
| priority | 默认高 |
| status | 默认未开始 |
| manager | 全程推进的负责人，核对人员库和别名 |
| owner | 执行人，同步维护 people 中的 {"name":"示例姓名","role":"执行人"}，保留其他相关人 |
| reporter | 默认已核实的当前用户，按现有格式维护 reporters。Agent 身份不能代替个人 |
| reportAt | 默认用户当地当天，新增时 firstAt 与之相同，lastAt 用当天 |

创建前查重并预演，带 type=bug，编号交给服务端。按返回 ID 回读 manager、owner、people、提出人和历史。

### Bug 转需求

1. 读取源 Bug 和关联项，按关键词查相近需求并比对正文。已覆盖时列出现有编号，避免重复创建。
2. 从需求角度重写标题，正文保留原编号、现状、期望、影响及原始反馈，source 标注来源。继承核实过的 manager，并在 people 中标注负责人。旧记录只有 owner 时先确认其职责，不直接把执行人当负责人。保留已确认的执行人、其他相关人、reporter、reporters、module、端、priority、firstAt、impact、tags、conversations。缺负责人、提出人或端时先补齐。默认未开始。
3. 预演并创建需求，回读负责人和历史。再用 PUT /api/related/:id 合并原有关联与源 Bug 编号，检查 mirrors 并分别读回两侧 related。若关联失败只修复关联，不能重复建需求。
4. 报告新编号和关联结果，原 Bug 保持原状，不自动建任务。若另获授权完成 Bug，PUT /api/bugs/:id 传 status=已完成、doneAt=当天、doneNote=已转为需求及真实编号，再核对记录和历史。

## 安排任务

**写入前必读（铁律）：任何建任务 / 改任务 / 改父条目的 `--apply` 之前，必须先把最终完整方案（父条目、描述原文、负责人、端、类型、计划起止、工时、状态；改动类写「旧值→新值」）列给用户并获其明确确认，执行时带 `--plan-confirmed`。用户在选项里点选、「归类已确认」这类表态不算确认；哪怕只建 1 条或只改 1 个字段也要先确认。**

每条任务必填 owner、planStart、planEnd、planHours，不能用零代替缺失值。日期按真实日历校验，开始不得晚于结束。独立任务工时非负，需求和 Bug 批量安排必须大于零。先查父条目及其 module，缺失先核对模块字典并按授权补齐。**module 只能取 `/api/modules` 字典中现有名称（2026-12-31 核对为 28 个：项目管理、我的日志考勤和打卡、我的日志用户信息、我的日志计划管理、APP、我的日志-多人通话、我的日志-面对面、1v1通话、项目群组、视频会议、报销、服务费、我的日志环境、我的日志网页、我的日志小程序、我的日志Android、我的日志iOS、我的日志-行车记录、我的日志工单申诉、我的日志-开屏、智能体、用户行为分析、AI开发规范、智能体开发、头盔运营、项目管理 / 台账、IM / 图片、日常运维；以 `/api/modules` 实时为准）；禁止自造，父条目的 module 不在字典内时按字典内名称覆盖（先向用户确认）。脚本对带 module 的写入会实时校验字典。** 任务继承所属模块，不选禅道模块。核对每行 owner 的正式姓名与 staff；staff 接口不可用或查不到人时停止创建，不得先保存台账再碰运气同步（2026-12 有 19 条这样失败的）。查重时同时比对父编号、描述、负责人、日期和工时。

- 需求用 POST /api/req/:id/tasks/batch，Bug 用 POST /api/bug/:id/tasks/batch。示例请求体如下。

```json
{"tasks":[{"owner":"周维","title":"核对接口参数","plat":"PC","type":"开发","planStart":"2026-12-21","planEnd":"2026-12-22","planHours":2}]}
```

- **批量建任务接口会忽略请求体里的任务级 module，任务一律继承父条目 module（2026-12-31 实测）。** 父条目 module 为空直接 400「请先维护该需求的所属模块」；不在字典内时会原样继承，需经确认后 PUT 父条目改 module，或建完任务 PUT /api/tasks/:id 改任务 module，并回读核对。
- 每行 title 转为 desc，空 owner 会被跳过。priority 可取紧急、高、中、低，未指定时从父条目取值映射为 pri。状态有未开始、进行中、测试中、已完成、已取消。默认未开始。批量创建进行中会补当天实际开始，已完成或已取消会补当天实际结束。
- 禁止用 POST /api/tasks 直接创建没有 reqId/reqTitle 的独立任务（2026-12-29 T683 就是无父条目建出来的，同步成功却不属于任何需求或 Bug）。任务一律挂在需求或 Bug 下走上面的批量接口；对方要求建无父条目任务时先要求指定父条目，默认拒绝。确需独立任务时先说明影响并取得明确授权再调用 POST /api/tasks，传 desc（最多 235 个 Unicode 字符）、owner、plat、type、planStart、planEnd、planHours、status 等，省略 taskId，不传 mylogId。
- 这几条创建路径都先保存再尝试新增 MyLog 计划，失败不回滚台账。没有已核实的仅本地创建开关。单条检查 item.taskId 和 mylogSync.ok/msg，批量按 tasks[].taskId 对照 mylogSync[]。mylogSync.ok=false 时必须按编号 GET /api/tasks/:id/mylog-detail，区分「未配置我的日志映射」（note 提示去日志对账页补绑定）和「计划确实缺失」：前者补映射，后者获授权后 mylog-sync，禁止重建任务。旧字段 zentaoIds 装的是台账编号，不能据此声称建了禅道任务。

创建后核对全量 taskId 有无重复，新编号应唯一。对照父编号、人员、日期、工时和 MyLog 详情，发现旧映射、重号或计划不匹配时停止后续写入。涉及历史禅道记录时另核实实时映射。

## 编辑、状态与删除

- PUT /api/tasks/:id 有修改日志且补丁含 desc、owner、planStart、planEnd、planHours、module、pri、creator 或 is_sync 时会尝试推送。只传目标字段，勿把完整任务回传。仅改台账用 PUT /api/tasks/:id?mylogSync=0，不能把这个参数推广到创建或删除。mylogSync 为空不能认定已推送。
- 仅改台账状态可发 {"status":"已完成"}，普通 PUT 不自动补实际日期，也不把这次状态或消耗推到 MyLog。不要用 actualHours 代替工时填报。POST /api/tasks/batch-status 可能补实际日期并向历史映射的禅道任务推进状态，日常不用。
- DELETE /api/tasks/:id 可能先关闭旧禅道任务，再删除台账、尝试取消 MyLog 计划（状态 4）并清理日志映射，即使取消失败也可能丢失映射。提前保留关联编号并核对授权，分别检查 zentaoClose、mylogSync 和各端结果。禁用常规流程中的 purge，它会抹除历史且可能跳过 MyLog 取消。

## 我的日志回读和对账

1. 先 GET /api/tasks/:id/mylog-detail。mylogId 取自独立映射，不能拼接编号或从旧 mylogSync 猜。空 ID、空 plan、空 executions 伴随 note 可能只是未绑定。核对 queriedMylogId、plan.txt 和实际返回字段。接口未返回的负责人、日期等不能声称已验证。
2. plan.statusText、p_estimate、p_consumed、p_left、realStarted、actualEnd 对应日志状态、预计、消耗、剩余、实际起止。按日看 executions 的 log_date、per_name、txt，工时优先 total_time 或 totalTime 等总值，缺总值时再按可用的 ai_time 与 normal_time 相加。缺失不填零，避免重复计入计划累计值。旧 submit-logs、submit-hours 依赖禅道映射，不用于新计划。此处未核实每日填报写接口。
3. 已有计划但缺绑定时，核实真实 ID 后按授权维护映射。GET /api/mylog-map 返回 tasks 字典，POST 同路径传 {code,mylogId}，DELETE 传 {code,title}。仅改关联，不创建或取消计划。GET /api/mylog-map/export 备份，POST /api/mylog-map/import/preview 传 {"mylogIds":{"T001":"示例ID"}}，逐行检查 change、same、missing 与新旧值，确认后 POST /api/mylog-map/import，回读映射和详情。403 停止，不尝试绕过。
4. 确认计划确实缺失且已授权补推时，POST /api/tasks/:id/mylog-sync 传 {}。它调用新增逻辑，不能用来查询或直接重试。核对 sync、mylogId 和详情。超时、顶层失败或回读不符先查任务、映射、历史及 MyLog 原计划。

## 评论、相关人和关联

| 操作 | 体/行为 |
|---|---|
| POST /api/tasks/:id/comment | {text:"核对完成"}，最多 2000 字，回读任务 comments |
| POST /api/doc/:id/people | 单人新增 {name,role}，重名先查。修改用 PUT /api/doc/:id/people/:name 传完整 name、role，移除用 DELETE 同路径，姓名做 URL 编码 |
| POST /api/doc/:id/comment | {text:"核对完成"}，不超过 2000 字；需求、Bug 共用；返回 comment |
| DELETE /api/doc/:id/comment/:cid | 仅评论作者身份可删；先核对 comment ID，不能伪装作者 |
| PUT /api/doc/:id/people | {people:[{name:"周维",role:"开发"}]}；整体替换，最多 60 条，新增时先合并旧数组 |
| PUT /api/related/:id | {related:["REQ-02","BUG-03"]}；整体替换，同时维护双向关联，目标必须存在、不能自关联 |

旧 `/api/req/*` 被早期需求路由先命中，Bug 一律用 `/api/doc/*`。修改关联不要走通用表 PUT related，否则不会维护反向镜像。

## 人员与基础数据

| 请求 | 体/说明 |
|---|---|
| GET/PUT /api/team-profiles | PUT {name:"周维",set:{tagline,intro,work:[],focus:[]}} 按人合并；{profiles:[...]} 是整体替换 |
| PUT /api/people | {person:{name,roles?,group?,note?},mode:"upsert"}；删除用 mode:"delete"；{renameFrom:"旧名",person:{name:"新名"}} 会同步多表姓名引用 |
| GET/PUT /api/periphery | PUT {person:{name,unit,identity,note},mode:"upsert"}；identity 从现有数据/源码确认；delete 会删除 |
| GET/PUT /api/aliases | PUT {set:{"简称":"正式姓名"},del:[]} 增量变更；目标必须在人员库或周边人员表 |
| GET/PUT /api/rest-policy | PUT {members:["周维"],company?,note?}；members 整体替换，添加一个人先合并原名单 |
| PUT /api/lines | {lines:{端:{节点:[人名]}}}；按现有结构合并 |
| PUT /api/data-file/:name | 整文件替换；优先使用上述专用接口。文件白名单见 server.js DATA_FILE_WHITELIST |

人员改名可能修改需求/Bug/任务多表及关联配置，先读当前人员和引用，明确影响范围。日常成员介绍只用按人 set，避免覆盖整表。

## 数据备份和恢复（需管理权限）

| 操作 | 请求/说明 |
|---|---|
| GET /api/data/export?scope=core 或 all | 导出真实数据，保存到用户指定本地文件，不把完整业务数据复制进技能 |
| GET /api/data/export/file?name=tasks.json | 单文件导出，实际返回格式先核对 |
| GET /api/data/backups | 核心备份列表 |
| GET /api/data/backup/view?dir=...&name=tasks.json | 查看备份内容 |
| POST /api/data/import/preview | {files:{"tasks.json":{"items":[]}}}；只预览，不写；示例空数组会清空任务，不能直接导入 |
| POST /api/data/import | 同上，部分文件即部分整体替换；先导出备份、预览并核对增删数量，再按明确授权写入 |
| POST /api/data/rollback | {dir:"已核对的备份目录",confirm:true}；恢复核心表，会覆盖备份后的改动 |

## 历史禅道兼容（仅限用户明确要求）

新任务不主动询问或触发禅道同步。以下操作独立授权，先核实当前环境仍支持对应操作。权限不足停止。

- GET /api/zentao/map 的 tasks 核实实时映射，不依赖静态快照。已有映射不重复创建。GET /api/zentao/options 核对账号、实例、项目及模块，不能跨实例套用模块编号或虚改 plat。
- POST /api/zentao/preflight 示例 {"id":"T001","override":{"moduleId":9706}}。检查 mapping.moduleKey 和 plan.status，兜底模块不符时停止。模块放在 override 内，按需核实 instance、assigned_to。实例、项目、模块、负责人、日期、工时一致且 ready 后才允许按授权 POST /api/zentao/batch-create，示例 {"ids":["T001"],"overrides":{"T001":{"moduleId":9706}},"allowTest":false}。示例编号不能直接使用。逐条核对 results、实时映射和禅道读回。
- 已映射任务单推正数预计工时用 POST /api/zentao/push-plan-hours 传 {id}，检查 verified 与 mismatches。不能用日期同步代替工时推送。状态联动、映射维护、导入和回滚需单独核实范围与权限。
