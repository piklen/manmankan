# 条件贡献与落选追溯

**加一条条件，原来那批样本的统计结果改变了多少？** 先用 [研究程序](programs.md) 的 `event` 定义基础事件，再把想检验的命名条件放进 `analysis.audit.rules`。慢慢看先固定基础事件的代码和日期，然后在每个事件发生当天核对这些条件。交易日、范围、公式和行情都与主程序共用。

例如，先找收盘高于开盘的股票日，再观察其中同时满足收涨和缩量的情况。以下日期、公式和窗口仅演示语法。

```json
{
  "as_of": "2026-12-11",
  "lookback_days": 10,
  "sample_policy": "every",
  "event": "close > open",
  "metrics": {"日变化": {"field": "change_pct"}},
  "rules": {
    "收涨": "日变化 > 0",
    "缩量": "volume < lag(volume, 1)"
  },
  "paths": {"windows": [1, 3, 5]},
  "analysis": {
    "only": true,
    "audit": {
      "rules": ["收涨", "缩量"],
      "pairs": true,
      "trace": {"rule": "收涨", "mode": "marginal", "status": "removed", "window": 3, "outcome": "positive"}
    }
  }
}
```

保存为 `audit.json`，先检查公式和本机数据，确认范围、资料缺口和统计后再读个例。

```bash
kan program audit.json --check
kan program audit.json --plan
kan program audit.json --counts-only
kan program audit.json --report audit
kan program audit.json --report trace
kan program audit.json > audit-result.json
```

给 AI 分步读取时，`--report audit` 取条件统计，`--report trace` 单取追溯页，二者都带上日期、覆盖和警告。要同时看其他分析的汇总可用 `--counts-only`，此时不含逐股追溯，也不能与 `--report trace` 合用。

用 MCP `kan_program` 时把同一对象传给 `program`，默认返回概览。只想读取一项时另传 `view="audit"` 或 `view="trace"`。Python 使用 `kan.api.ResearchProgram` 和 `run_program`。完整运行返回 `analysis.audit.trace` 的指定证据。不需要主事件路径明细、模拟或独立对照时，可像示例一样启用 `analysis.only`。未声明 `paths` 时仅统计条件分组，无法按之后的表现查反例。

## 先固定分母

- `audit.rules` 可引用 1–32 个不同的命名布尔步骤。想知道收涨的影响时，基础事件要在检查收涨**之前**确定。若在 `event` 里已经要求收涨，入样时已经排除了未收涨的股票日。
- 按主程序的 `sample_policy` 和 `analysis.sample_dates` 一次性采样。默认 `first` 只采基础事件首次成立，用 `every` 逐日入样，用 `non_overlapping` 在基础事件之间留出最长路径窗口。增加、移除、调换审查条件都不会重新选取事件日期。若想让两个定义分别判断首次成立，另用 `analysis.compare`。
- `analysis.audit.overall.total` 与 `coverage.events` 相等。一个股票日算一次，同一股票可以出现多次。完整结果和摘要的 `matched_codes` 是截止日符合**基础事件**的代码。参数实验和审查同时使用时，审查使用第一组参数。
- `overall` 同时要求全部审查条件成立。可判断且全部通过记作 `kept`，可判断且有条件未通过记作 `removed`。任意一项未知都单列为 `unknown`，即使另一项已明确不通过。三者之和为 `total`。

## 三种逐项对照

每项返回在 `analysis.audit.rules[]`，名称见 `name`。各项的 `total` 指进入这次对照的股票日数。

| 视角 | 进入本次对照的样本 | 可以回答的问题 |
|---|---|---|
| `standalone` | 全部基础事件 | 只增加这一项，有多少保留、剔除或未知？ |
| `funnel` | 排在它之前的条件都明确成立 | 按写入顺序逐步加入，本步又筛掉了多少？ |
| `marginal` | 除它以外的其他条件都明确成立 | 去掉它之后再加回来，哪些股票日恰好只被它排除？ |

顺序漏斗里，上一步保留才进入下一步，未知当步单列。漏斗最终保留数与整体一致。先未通过、后面又有未知的事件会在漏斗前面被剔除，而在 `overall` 属于未知，因此不要将逐步剔除数相加作为整体剔除数。边际视角的 `unknown` 是其他项全通过、只剩本项无法判断的事件。

`detail` 可以填 `all`（默认）、`standalone`、`funnel`、`marginal` 或 `counts`，决定哪些逐项对照返回窗口统计。每项的三组计数和整体窗口始终保留。首次检查大量条件可用 `"detail": "counts"`，再指定需要的视角。

打开 `pairs` 后，`analysis.audit.pairs[]` 会列出每对条件的共同可判断数、未知数、两项都通过、两项都剔除及只有一边剔除的数量。在两者都可判断的事件中，`overlap_pct` 将同时剔除数除以至少一个条件剔除的数量。两项都没剔除任何事件时返回 `null`。高重合只说明这批样本中的筛选结果相似。

## 组间差异和条件贡献

每个 `windows[]` 以事件日收盘为起点，按独立的交易日窗口核对复权收盘路径。`known` 合并当前视角的保留和剔除组。条件未知组的后续数据在 `unknown` 单列。每组均返回完整数 `complete`、未到期数 `pending` 和提前出现行情缺口数 `missing`。分母为零的比例和差值返回 `null`。上涨采用严格大于零，持平也进入完整分母。

- `positive_delta_pp` 是**保留组上涨占比减去可判断原池上涨占比**，单位为百分点。
- `mean_delta_pp`、`median_delta_pp` 以相同方向比较完整样本的平均涨跌幅和涨跌幅中位数，单位也是百分点。中位数直接取自合并后的分布。
- 假设 100 个可判断且完整的事件有 50 个上涨，剔除 10 个，其中 1 个上涨。保留组上涨占比为 49 ÷ 90，即 54.44%。相对可判断原池的变化为 **+4.44 个百分点**。保留组和剔除组之间相差 44.44 个百分点，这是另一个问题。

每个入样股票日等权，结果描述历史价格，未计入成交约束或费用，也不代表组合回报。集中在同一天、重叠窗口或反复出现的股票可能影响结果。跨期检验时先固定条件和验证日期，再分段查看各段的完整样本与缺口。

## 查反例和排查某只股票

使用 MCP 时，若概览的 `follow_up.dynamic_trace` 为真，可以在 [kan_replay](mcp.md#沿用同一次运行) 中传 `run_id` 和 `trace`，不必事先选好反例。追问默认取 5 条。保存到文件的结果只能回看当时生成的明细。

程序中显式传入 `analysis.audit.trace` 才生成对应明细。`trace: {}` 返回基础事件在合取所有审查条件后的分组，按日期倒序、代码升序。默认 `offset: 0`、`limit: 25`，单页最多 500 行，页内 `total` 是符合追溯查询的全部数量。追溯过滤和分页只影响明细，主事件及各组统计不变。

- 示例的 `trace` 只查缩量成立、收涨未通过、三日后收盘涨幅为正的历史样本。将 `status` 改为 `kept`，`outcome` 改为 `negative`，可查保留后下跌的事件。
- `rule` 选择待核对的一项，`mode` 选择上面的三种视角之一，默认 `standalone`。省略 `rule` 时看所有条件合取。`status` 可选 `all`、`kept`、`removed` 或 `unknown`。`window` 须来自 `paths.windows`。`outcome` 按该窗口过滤 `positive`、`flat`、`negative`、`pending` 或 `missing`。
- 想追溯某股某日为什么不在名单中，将 `trace` 替换为 `{"codes":["000001"],"dates":["2026-12-08"]}`。每次最多指定 50 只，省略日期时查看研究区间内的全部交易日。`in_scope`、`eligible`、`matched`、`sampled` 分别说明范围、入样日期、基础条件和实际是否入样。可用 `status: "unselected"` 单查未入样原因。显式指定代码时还可能看到 `unreached`，即已入样却未进入指定步骤的对照池。
- `failed` 和 `unknown` 列出当日所有审查条件中明确失败与无法判断的名称。对照当天的 `values`、`peer_counts` 和程序里的原公式，可以核对触发项及有效同行数量。原范围外的股票不填造分项数值。

历史价格不预示未来，不构成投资建议。程序和明细可能包含私人代码与研究条件，只交给信任的工具。
