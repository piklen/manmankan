# 用市场环境比较多组参数

问题示例：相同的放量条件在市场上涨股票占比不同、均量周期不同时，事件数量与后续路径有哪些差异？在另一个时间段中，还能观察到相似的差异吗？

网页在「我的研究 → 研究程序」选择「市场环境与参数实验」。填写事件条件，比如 `放量 and 上涨占比 >= 50`。在「市场、财务与研究实验」编辑变量、参数和验证起点。点击「检查数据」，确认样本范围、所需日期与缺失数据，再运行。数值仅演示输入形式。

## 核对下跌占比的分母

`market` 里的 `decline_pct` 使用全市场日线当日有效的 `pct_chg`，含 ST。完整结果 `market[]` 按日期列出 `breadth_basis`、`declining_stocks`、`valid_stocks` 和 `missing_stocks`。缺失数以同日日线与因子代码并集为基础，未出现在两份资料中的股票不在分母内。

限定历史非 ST 名单时，按相邻交易日复权收盘和两天正成交量另算。下面把可比数与下跌数都写成事件，用同一程序的主事件与独立对照计数。以 `coverage.matched` 为分母，以 `analysis.comparisons[0].coverage.matched` 为分子，分母为零时占比未知。按日期保留范围总数及可比数的差额，结合 `excluded_st` 查看排除数。零成交不会进入任一计数。

```json
{
  "universe": "all", "lookback_days": 1, "sample_policy": "every",
  "historical_scope": {}, "exclude_st": true,
  "market": {"全市场下跌占比": {"field": "decline_pct"}},
  "metrics": {"单日变化": {"field": "change_pct"}},
  "rules": {
    "两日可比": "volume > 0 and lag(volume,1) > 0 and 单日变化 == 单日变化",
    "池内下跌": "两日可比 and 单日变化 < 0"
  },
  "event": "两日可比",
  "analysis": {"compare": ["池内下跌"]}
}
```

`kan discover --window 1` 则沿用观察范围的成员与相邻复权收盘。核对 `current_start`、`as_of` 及 `market.current` 的 `down`、`available`、`missing`、`negative_share`。前一窗口的比较另需再往前一天。

## 一份完整程序

```json
{
  "title": "市场参与度和均量窗口",
  "historical_scope": {},
  "lookback_days": 60,
  "sample_policy": "first",
  "market": {
    "上涨占比": {"field": "advance_pct"},
    "指数位置": {"field": "ma_gap_pct", "benchmark": "000300.SH", "window": 20}
  },
  "rules": {
    "放量": "volume > mean(volume, 均量天数)",
    "当日环境": "上涨占比 >= 广度"
  },
  "event": "放量 and 当日环境",
  "sweep": {
    "axes": {"均量天数": [5, 10], "广度": [30, 60]}
  },
  "analysis": {"breakdown": {"metric": "指数位置", "cuts": [0]}},
  "paths": {"windows": [1, 3, 5]}
}
```

保存为 `study.json` 后执行以下命令。默认读取本机资料，补齐缺失资料时在运行命令中追加 `--sync`。预检与校验分别执行。

```bash
kan program study.json --check
kan program study.json --plan
kan program study.json --summary > report.json
```

### 市场环境

每项 `market` 变量可直接用于 `rules`、`event`、分组或逐股核查。市场环境独立于个人股票池和行业过滤，限定一个股票也能对照全市场。每个市场日单独对齐，不借相邻日填空。

| 字段 | 定义 |
|---|---|
| `advance_pct`、`decline_pct` | 全市场有效日涨跌幅中大于零或小于零的占比，单位为 %，平盘计入分母 |
| `median_pct`、`valid_count` | 同一范围的涨跌幅中位数及有效股票数 |
| `amount_yi` | 该范围成交额之和，单位亿元。任一金额缺失时返回未知 |
| `return_pct` | 指定指数或 ETF 的 N 日收盘变化，需连续 N+1 个有效收盘 |
| `ma_gap_pct` | 收盘相对含当日 N 日均线的偏离百分比 |
| `drawdown_pct` | 收盘相对含当日 N 日最高收盘的变化，结果小于等于零 |
| `volatility_pct` | 近 N 个日涨跌幅的样本标准差，至少 2 个日变化，未年化 |

前五个分布字段按 [TuShare 日线](https://tushare.pro/document/2?doc_id=27) 中的有效 `pct_chg` 计算，只用当日全市场截面。全市场情绪与限定范围内的 `scope_share` 分母不同。后四个指标各自指定 `benchmark` 和 `window`，可以同时比较不同指数和 ETF，后续路径的基准仍取程序顶层的 `benchmark`。

### 参数实验和时间分割

- `axes` 中每个参数都要在事件或命名公式中出现，可替换数值门槛或函数所需的整数窗口。变量名不能与日线字段、公式和输入重名。最多 6 个轴，笛卡尔积最多 64 组。预检显示实际组合数，按所有组合需要的最长回看时间读取资料。
- 参数按输入顺序遍历，各轴第一个取值构成基准。主名单、历史明细、分组与 `--events-jsonl` 对应基准。要逐股检查另一个组合，把对应参数改成只含该值的列表即可。每组独立采样，`added_events` 和 `removed_events` 按股票代码与交易日相对第一组计算。
- 可选的 `sweep.validation_start` 使用 YYYY-MM-DD 格式的市场交易日。设置后，价格路径结束日严格早于验证起点的完整样本计入前段。事件在验证起点或之后才计入后段。跨界的完整样本列为 `crossing`，仅参与全期均值。未设置时，前段包含全期，后段为空。验证期可使用此前已经公布的事实进行指标预热。
- 每组每个窗口均核对 `complete`、`missing`、`pending`。完整个股路径数等于 `train_count + crossing + validation_count`。成交模拟按自己的有效数计算净变化，两端满足约束才有净值。没有合格样本时均值为空。
- `sensitivity` 在其他参数保持相同时，按本轴取值从小到大配对相邻两组，汇总窗口平均涨跌幅差值的绝对值，单位为百分点。按配对等权，只有两边都有有效样本才计入。验证期使用单独的配对数。没有显著性检验或自动选优。

同一股票可以多次入样，事件之间也可能共用行情。时间分割不能消除反复试验带来的选择偏差。应在看结果之前确定验证起点，保留所有组合和无样本的窗口。历史表现仅供研究，不构成投资建议。

### 组合其他输入

参见[历史范围](historical-scope.md)、[财报与分钟区间](research-inputs.md)、[成交模拟](execution.md)和[价格基准](programs.md#写一份程序)。分钟信号与日线一起在收盘后判断。需要分钟时点已经知道的日线值时，请明确使用上一交易日数据。
