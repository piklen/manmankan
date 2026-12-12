# 跨日期核对原池与分组

在不同日期记录了原始名单、分组理由和疑点，怎样回头检验这些分组与后续价格变化的关系？`kan cohorts` 接受当时的记录，固定每批成员和日期，分别对照同日原池与余组。它允许两组重叠。每只股票在同一天只核对一次行情，所属的各组共用这次结果。

若只想跟踪一份已保存的 `trend`、`program` 或 `experiment` 结果，可以直接用 `kan follow`。若要从历史公式重新生成事件，见[研究程序](programs.md)。

## 一份可运行的输入

以下代码、日期和分组文字仅演示格式，无现实含义。请把文件保存为 `batches.json`。

```json
{
  "as_of": "2026-12-11",
  "windows": [1, 3],
  "batches": [
    {
      "date": "2026-12-07",
      "pool": ["000001", "000002", "000006", "000008"],
      "groups": {
        "甲": {
          "codes": ["000001", "000002"],
          "reason": "按第一版记录分组",
          "counterevidence": "同批样本很少",
          "evidence": {
            "000001": {"reason": "当时资料齐全"},
            "000006": {"counterevidence": "当时缺一项记录，未归入甲组"}
          }
        },
        "乙": {"codes": ["000002", "000006"]}
      }
    },
    {
      "date": "2026-12-10",
      "pool": ["000001", "000002", "000008"],
      "groups": {
        "甲": {"codes": ["000008"]},
        "乙": {"codes": ["000001", "000008"]}
      }
    }
  ]
}
```

```bash
kan cohorts --schema
kan cohorts batches.json --check
kan cohorts batches.json --counts-only
kan cohorts batches.json --summary
kan cohorts batches.json > outcomes.json
```

默认只读本机日线和交易日历。传 `--sync` 显式补齐所需市场截面。用 `kan cohorts -` 从标准输入读取 UTF-8 JSON。`--check` 只校验结构、重复和成员归属，实际运行才核对交易日历。

MCP 工具 `kan_cohorts` 直接接收上面的 JSON 字段。另可传布尔值 `summary`、`counts_only` 或 `sync`，无需提供文件路径。Python 调用同一服务。

```python
from pathlib import Path
from kan.api import CohortRequest, cohort_output, run_cohorts

request = CohortRequest.model_validate_json(Path("batches.json").read_text(encoding="utf-8-sig"))
result = run_cohorts(request)
print(cohort_output(result, counts_only=True))
```

## 记录规则

- `batches` 含 1–252 批，每个市场交易日一批，按事件日升序输出。统一的 `as_of` 默认为最近已收盘交易日。窗口为事件收盘后的 1–120 个市场交易日，可给 1–8 个不同长度，默认 1、3、5、10、20 日。
- `pool` 放原始范围内的全部六位代码，包含没进入任何组的成员。每批 1–10,000 个，不可重复。跨日期再次出现是新的观察。
- 每批 `groups` 可以有 1–32 组。组名相同才跨批汇总。某日未声明组名，该日不参与此组的对照。显式写 `"codes": []` 表示当天记录了此组，但没有成员。
- `codes` 只能引用当日原池中的代码，同组内不可重复。组间可重叠。组内的 `reason`、`counterevidence` 可省略，也可在 `evidence` 按代码单独记录，包括为何未将某个原池成员分入该组。文字只随完整结果返回，不会改变分组或触发外部查询。
- 保留原始版本和记录日期。程序无法验证名单是否确实形成于当日。事后根据价格重新划组会改变研究问题。

## 先读总数，再看日期

| 输出 | 核对方法 |
|---|---|
| `coverage` | `observations` 是各批原池人数之和。`symbols` 是跨日期去重数。`missing_start` 是事件日无有效行情的次数。`ungrouped`、`overlapping` 分别统计未分组和进入至少两组的股票日，每个股票日各计一次 |
| `overlaps[]` | 仅在两个组名都有记录的日期上，给出各自累计人数和共享人数 `shared`。重复进入三个组的成员会出现在三对对照中 |
| `pool[]`、`groups[组名][]` | 按 `window` 查找原池或分组的跨批结果。各组独立统计，不能相加当作原池人数 |
| `daily[]` | 每批单独核对 `pool`、`groups` 和配对差值。精简方式 `--summary` 保留此表，`--counts-only` 省去此表 |
| `batches[]` | 完整输出另含原池、组别、理由和反证。`outcomes[代码].paths[]` 提供窗口状态、结束日或首次缺口、涨跌和按收盘计算的最大回撤 |

**两种平均值回答不同问题。** 每个窗口都满足 `total = complete + pending + missing`。完整成员按事件日复权收盘到窗口末日的变化计算。`mean_return_pct` 对每个完整股票日等权，`positive_ratio_pct` 的分母是完整次数。`equal_weight.mean_pct` 先算各批完整成员的等权均值，再对有效批次等权。例如一批两名成员平均变化 3%，另一批一名成员变化 −3%，按成员平均为 1%，按日期平均为 0%。

- `equal_weight.days` 是至少有一名成员完整的日期数，`positive_ratio_pct` 是其中日均变化严格为正的比例。若部分成员存在缺口，另看 `full_days` 和 `full_mean_pct`，仅对非空且所有原成员都完整的日期统计。
- `remainder` 为当日原池去掉本组后的全部成员，可能包含其他组以及未分组成员。示例第一批中，甲组的余组为 `000006` 与 `000008`，同时进入甲乙的 `000002` 不会进入甲的余组。
- `daily[].groups[组名][]` 的 `vs_pool_pp` 和 `vs_remainder_pp` 分别为本组均值减同日原池均值、减同日余组均值，单位为百分点。任一侧没有完整成员则为 `null`。跨批结果 `vs_pool.mean_pp` 与 `vs_remainder.mean_pp` 只对有配对的日期等权，同时给出配对日数 `days` 和差值为正的日期占比。
- 事件日缺失、窗口途中出现缺口都归入 `missing`。截至观察日没有遇到缺口但还没走完窗口才是 `pending`。不会因缺行情重新选择成员、推迟事件或填零。

统计只描述历史变化。窗口可能相互重叠，重复出现的成员也可能使观测相关，日期等权均值不代表可连续复利的账户表现。这里不模拟成交、费用和资金占用。仅供研究，不构成投资建议。
