# 交叉题材、产业链与风格的逐日对照

同一只股票可以属于多个研究分组。把有生效期的自带名册和按日判断的条件放在一起，能核对一段变化出现在多少个成员身上、是否随市场一起变化，以及相同股票是否被几个组同时计入。历史数据不预示未来，不构成投资建议。

## 运行一次

以下代码与分组是演示用的自定义样本，不代表实际产业归属。将内容存为 `segments.json`。

```json
{
  "universe": "codes",
  "codes": ["000001", "000002", "600519"],
  "lookback_days": 10,
  "sample_policy": "every",
  "market": {"市场上涨占比": {"field": "advance_pct"}},
  "rules": {"成交量增加": "volume > lag(volume, 1)"},
  "event": "close > open",
  "analysis": {
    "only": true,
    "segments": {
      "window": 5,
      "groups": {
        "示例环节": {
          "source": "演示名册第一版",
          "members": [
            {"code": "000001", "start": "2024-01-01"},
            {"code": "000002", "start": "2024-01-01", "end": "2025-12-31"},
            {"code": "600519", "start": "2026-01-01"}
          ]
        },
        "成交量变化组": {"rule": "成交量增加"}
      },
      "market": ["市场上涨占比"],
      "overlaps": true,
      "daily": true
    }
  }
}
```

```bash
kan program segments.json --plan
kan program segments.json --report segments --counts-only
kan program segments.json --report segments
```

MCP 使用 `kan_program`，将示例放在 `program`，另传 `report="segments"`。Python 使用 `run_program`，从结果的 `analysis.segments` 取报告。默认只读本机，明确加 `--sync` 时补齐程序要求的行情。固定日期可设置顶层 `as_of`，要按历史上市范围核对可设置 `historical_scope`。输入名册本身不触发新数据源。

## 如何划组

- `groups` 允许 1–32 组。每组二选一，传 `source` 与 `members`，或用 `rule` 引用程序中已命名的布尔步骤。数值步骤需先写明分界条件。
- 名册以自然日闭区间生效，`end` 留空表示持续有效。组内同一代码的区间不能重叠，所有组合计最多 100,000 个区间。请用当时已知且已生效的日期，工具无法独立核验自带材料。
- 名册成员与当日研究范围取交集。生效但不在当日范围的数量见 `outside`。条件组按当日结果判断，无法判断者见 `unknown`。两者都不计入组内人数 `total`。
- `window` 是截至每个交易日的滚动涨跌窗口，默认 1 日，最多 120 日。窗口须有连续 N+1 个有效收盘，按程序复权价格计算。归组使用窗口末日身份，不要求整个窗口持续在组内。
- 主条件的 `evaluated` 和 `matched` 分别是当日可判断数、命中数。归组不会改变原研究范围、主事件条件或取样。逐日分析覆盖整个回看期，`eligible` 只标注是否允许作为事件起点。

## 先看截止日，再核对变化

`scope` 是截止日原范围统计。`groups[].latest` 给出各组同一口径的数据。需要每日详情时开启 `daily`，使用完整结果或 `--report segments`。`--counts-only`、`--summary` 和 `--report analysis` 会省略逐日分组表。

| 问题 | 核对方式 |
|---|---|
| 组内是否普遍上涨 | `positive / available` 只用窗口完整者，保留当期的有效人数。最大单股正涨幅占全部正涨幅的比例见 `max_gain_share_pct`，没有正涨幅时为空。 |
| 是否与原范围有差异 | `relative_pp` 为组内涨跌幅中位数减当日原范围中位数。按日等权观察 `mean_relative_pp`、`mean_positive_pct`。分母为 `valid_days`，其中严格高于原范围的天数为 `stronger_days`。 |
| 参与变化是否来自成员更替 | `paired` 固定为相邻两个交易日均在组内、两个窗口均完整的成员。`breadth_delta_pp` 为这批成员上涨占比的变化，转正与转非正数量分别见 `became_positive` 和 `ceased_positive`。首日或没有可比成员时不计算变化。窗口大于一天时两个滚动窗口有重叠。 |
| 组间有多少共同成员 | `overlaps=true` 返回截止日两两交集。先排除任一组归属未知者，剩余可判断数见 `known`。`overlap_pct` 为交集数除以并集数，空并集留空。各组人数不能直接相加。 |
| 与市场环境如何同步 | `market` 引用顶层同名变量。`links` 对组内相对涨跌和上涨占比分别计算与市场变量的同日 Pearson 相关系数。只使用两边都有数值的交易日，少于三个交易日或序列为常量时留空。相关性不能说明因果。 |
