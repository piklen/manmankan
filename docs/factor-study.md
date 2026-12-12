# 同日因子验证

想核对「同一天、同一批满足条件的成员，某个数值的高低与后续涨跌有没有关系」时，用[研究程序](programs.md)的 `analysis.factors`。先固定样本，再比较各组、各日期、各窗口。如果需要的是一条布尔条件筛掉了哪些事件，见[条件贡献与落选追溯](condition-audit.md)。

## 先跑一项核对

以下示例在有收盘价的股票日中，观察成交量和日内价格变化。分五组，同时控制行业和对数市值。日期、窗口和人数仅作语法演示。

```json
{
  "as_of": "2026-12-11",
  "lookback_days": 20,
  "sample_policy": "every",
  "event": "close > 0",
  "metrics": {"规模": {"field": "market_cap_yi"}},
  "rules": {"日内变化": "(close / open - 1) * 100"},
  "paths": {"windows": [1, 3]},
  "analysis": {
    "only": true,
    "factors": {
      "fields": ["volume", "日内变化"],
      "buckets": 5,
      "min_members": 20,
      "industry_neutral": true,
      "size_field": "规模",
      "validation_start": "2026-12-03",
      "pairs": true,
      "daily": true
    }
  }
}
```

保存为 `factors.json` 后，可先校验和查看本地资料覆盖，再读统计。缺少行情时按[研究程序的数据准备说明](programs.md)处理。

```bash
kan program factors.json --check
kan program factors.json --plan
kan program factors.json --report factors --counts-only
kan program factors.json --report factors > factor-report.json
```

- 在 Web 研究程序的「专项研究 → 因子验证」中勾选字段，运行后选观察窗口、统计时段，点击因子名核对组内统计和明细。
- 用 MCP 调用 `kan_program`，将同一 JSON 传入 `program`，先看默认概览，再给 `kan_replay` 传 `run_id` 和 `view="factors"` 读取因子报告。Python 调用 `kan.api.run_program(ResearchProgram.model_validate(...))` 读取 `result.analysis.factors`。
- 读取 `analysis.factors.results[]` 时按 `field`、`window`、`period` 定位。精简输出省去 `daily`。`--report factors` 可单独保留该表，仍需在请求中启用 `daily`。`analysis.only` 省去主事件路径明细和普通汇总，因子验证仍然使用 `paths.windows`。

## 对准样本与分母

每个事件是一只股票的一个交易日。沿用主程序的 `event`、`sample_policy`、`analysis.sample_dates` 和股票范围。默认 `first` 要求前一交易日明确不成立、当日成立。像示例这样逐日观察同一范围时应明确写 `every`。参数实验同时启用时，因子表对应第一组参数。

`fields` 允许 1–32 个不同的数值名称，可用日线字段、命名指标、研究输入、市场环境变量或数值计算步骤。用于判断条件的布尔步骤不接受。同日所有成员取值相同的市场变量通常没有横截面差异。

| 字段 | 怎样核对 |
|---|---|
| `dates` | 时段内允许入样的交易日数，包括没有入样事件的日期 |
| `events` | 入样总次数，全期等于 `coverage.events`。条件未知在主程序覆盖中单列 |
| `missing_factor`、`missing_control`、`singleton` | 依次剔除因子缺失、所需控制项不可用、按行业去均值时行业内仅有自身的事件 |
| `usable` | 以上三项从 `events` 中扣除后的数量，按每个因子独立确定 |
| `complete`、`pending`、`missing` | 可用事件中窗口完整、未到期、已出现行情缺口的次数，三项之和等于 `usable` |
| `too_few`、`constant` | 可用成员数不足或人数足够但因子无差异，未能分组的事件次数。二者与所有组的 `assigned` 之和等于 `usable` |

先用当天信息处理因子和分组，后续缺失不会让其他股票换组。后续涨跌按复权收盘价从事件日到窗口末日计算，遇到行情缺口保留缺失。只调整因子，不调整后续价格变化。这里不模拟成交，不扣费用。

## 控制项与分组

- `industry_neutral` 默认为 `false`，开启后将数值减去同一天、同一行业可用成员的均值。只有开启主程序的历史范围才逐日读取历史行业。当前或冻结目录回看历史有存续偏差。
- `size_field` 可引用 `market_cap_yi` 指标或估值输入 `total_mv`、`circ_mv` 的别名。市值须为正。对每个交易日单独拟合带截距的线性回归，保留因子对自然对数市值回归后的残差。与行业控制合用时，先将因子与对数市值都按行业去均值，再用同行业内的差异拟合一条共同斜率。若对数市值没有可用差异，保留去均值结果。
- `buckets` 为 2–10 组，默认 5 组。`min_members` 为 3–10,000，默认 3。先确认当日可用人数达到下限，按调整后的数值升序排列，并列者取平均名次。相对差在 `1e-12` 内的相邻数值视作并列。
- 从第 1 名起算，设平均名次为 `r`，人数为 `n`，组数为 `k`，组号为 `min(k, 1 + floor((r - 1) * k / (n - 1)))`。并列成员不拆分，较少的样本或大量同值可能留下空组。
- `buckets[]` 中 `assigned` 为当日已分组的人次，包含等待或缺失的路径。每日先对完整成员计算平均涨跌和上涨占比，再对该组有完整记录的日期等权平均，得到 `mean_return_pct` 与 `positive_ratio_pct`。`days` 给出实际使用的日期数。

## 判断跨日期的一致性

| 统计量 | 每天怎样计算 |
|---|---|
| `ic` | 当日因子与后续涨跌的 Pearson 线性相关 |
| `rank_ic` | 在同一批完整配对上重新计算两列的平均秩，取 Spearman 秩相关 |
| `spread_pp` | 最高组平均涨跌减去最低组平均涨跌，单位为百分点。只计两端同日都有完整样本的日期 |

相关系数要求当天完整配对数达到 `min_members`，两列均有差异。各项只对可计算的日期等权，分别给出 `days`、日均值 `mean`、样本标准差 `std`、均值除以标准差 `ir`（未年化）及严格为正的日期占比 `positive_ratio_pct`。少于两日没有标准差，标准差为零时没有 IR。无法计算用 `null`，不要填成 0。各组有效日期不同，直接相减两个组的总均值可能与 `spread_pp.mean` 不同。

`pairs: true` 会另外列出 `correlations[]`。每对因子只在当天共同可用的成员上计算数值和秩相关，无需后续行情。`matched` 是共同可用次数，`pearson.days`、`spearman.days` 是实际可算日数。两个因子的秩相关长期接近正一或负一时，值得核查两者的信息是否重复。配对数量随字段数增加，默认关闭。

## 划分验证期

`validation_start` 使用研究范围内的交易日，起点之前及从起点开始均须有可入样日。省略时沿用参数实验的验证起点。均未设置则只返回全期。

- `all` 保留全部样本。`crossing` 为从验证前开始、窗口到达或越过验证起点的可用事件数，`crossing_complete` 为其中已完整的次数。
- `train` 只计整个窗口在验证起点之前的事件。`validation` 从验证起点当天开始计。按市场交易日推算窗口，不跳过未入样日期。计数满足 `全期完整 = 验证前完整 + 验证期完整 + crossing_complete`。
- 同日因子相关不使用后续数据，直接按事件日期分期。选填的 `daily: true` 返回每个入样日、因子、窗口的逐日统计，跨界日标为 `crossing`，各组按低值到高值排列。

分期不会自动隔离事后挑选参数带来的偏差。应先固定公式、范围和分期，再读验证期。观察窗口可能重叠，同一股票可能重复入样，有效日期数不代表独立试验次数。以上只描述历史样本中的关联，不能据此推断因果或未来上涨概率。仅供研究，不构成投资建议。
