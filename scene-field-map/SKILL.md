---
name: scene-field-map
description: 生成「业务场景 → 业务模型 → 字段」三层脑图数据流图，输出零依赖单文件 HTML。当用户要梳理「某个业务动作改了哪些模型的哪些字段」「字段在哪些场景被新增或更新」「字段生命周期 / 写入链路」时使用。
agent_created: true
---

# 场景-字段脑图（scene-field-map）

## 用途

把业务场景对字段的写入关系画成可交互的脑图：左侧业务场景，点一下，右侧展开该场景涉及的模型和其中的字段。蓝色 = 新增（字段首次被写入），绿色 = 更新（已有值被改）。输出零依赖的单文件 HTML，双击即可打开。

## 何时使用

- 用户要「跟着业务把字段理清楚」「这个字段什么时候被写」「哪个动作改了这个字段」
- 一个业务动作会跨多个模型写字段，需要看清影响范围
- 要给非开发人员看的字段关系图

## 不适用

- 表之间的外键关系 → 用 ER 图 / Mermaid `erDiagram`
- 字段的值从哪张上游表加工而来 → 用数据血缘图

## 输入（缺一项就向用户确认，不要自己编）

1. 业务场景清单，按业务发生顺序
2. 每个场景 → 涉及哪些模型 → 哪些字段 → `create` / `update`
3. 字段中文名（`fields` 映射）

判定口径必须和业务确认：**`create` = 该字段首次被写入；`update` = 已有值被改**。

数据格式见 `references/data-schema.md`，可运行的样例见 `examples/order-example.json`。

## 工作流

1. 按 `references/data-schema.md` 组装 JSON，写入工作区临时文件 `data.json`
2. 执行：

```bash
python3 scripts/build.py --data data.json --out <输出路径>.html --title "业务名 · 字段数据流"
```

3. 按下方校验清单核对
4. 交付 HTML 的绝对路径

## 校验清单

- 每个场景展开后的字段数 = 输入 JSON 里该场景 `ops` 的条数
- 字段中文名全部来自 `fields` 映射，没有编造
- 每个字段的蓝/绿与 `type` 一致
- 深浅色模式下文字可读（模板用 CSS 变量，不要改成写死色值）

## 已知限制

- 场景超过 15 个时左侧列会很长：先按阶段分组，或拆成多份 HTML
- 字段名超过 14 字符会和中文名重叠：在数据阶段就建议缩短
- 单场景字段超过 20 个会超出屏幕：建议拆场景

## 资源

| 文件 | 用途 |
|---|---|
| `assets/template.html` | 可交互模板，数据占位符 `/*__DATA__*/{}` |
| `scripts/build.py` | 把 JSON 注入模板生成 HTML |
| `references/data-schema.md` | 数据格式说明 |
| `examples/order-example.json` | 订单示例数据 |
