# 研究程序

研究程序把一个问题拆成指标、公式和事件，再按交易日核对。例如，**此前 5 日内曾有收盘价高于前 20 日最高价，今天收盘回落且近两日均量减小，这种情况发生过几次？每次之后的 5 天、10 天、20 天分别发生了什么？**

## 在网页上复查一次事件

1. 运行 `kan` 打开本机网页，进入「我的研究 → 研究程序」页面（`/studies/program`），选择「突破后缩量回落」。选择示例只载入计算步骤。填写间隔交易日数，例如上面的问题填 5。
2. 设定股票范围、截止日与历史范围。展开「编辑指标与公式」，查看 `gap`、`vol` 和两步条件。近两日均量的对照组是紧邻此前的 5 日。
3. 点「校验程序」检查名称、参数和公式，确认后再点「运行程序」。默认只用本机资料。勾选「本次联网补齐缺失行情」会按需访问已配置的数据源。
4. 先看可判断的股票数，再查历史事件。点开一行，核对当天的分项数值、公式和后续路径。点「查看当日日线」检查价格。用「下载程序」保留输入，下一次可从「导入程序」载入同一份 JSON。

程序保存问题和参数。用「下载结果」保留当次的 `as_of`、`first_date`、`scope_codes`、`coverage` 和 `warnings`。程序文件和结果都可能包含私人股票代码，分享前请检查内容。

## 命令行与 AI

默认导出的模板留空 `event`。手动填写条件或在导出时传入 `--event`，变量和窗口均可修改。`pullback` 展示先后关系，`peers` 比较原范围与同行业，`index` 比较个股和指数在同一窗口的变化。

```bash
kan program --examples
kan program --example peers --event "rank >= 80 and spread > 0" | kan program - --check
kan program --example pullback --event "then(breakout, pullback, 5)" > program.json
kan program program.json --check
kan program program.json --counts-only
kan program program.json --summary
kan program program.json > result.json
```

| 操作 | 行为 |
|---|---|
| `kan program - --check` | 用 `-` 读取标准输入。只校验程序，不读取行情，不补数 |
| `kan program --example index --event "cross_above(spread, 0)" > index.json` | 导出指数对照示例。首次需要补齐基准时可运行 `kan program index.json --sync` |
| `kan program --schema` | 查看程序文件的 JSON Schema |
| `kan schema --section program --format json` | 查看程序结构、内置变量、函数、运算符和示例 |
| `kan schema --section metrics --format json` | 读取可用指标、单位、窗口和定义 |
| `--counts-only` | 返回日期、覆盖、路径统计及提示，省略代码和逐条记录 |
| `--summary` | 在统计结果上增加截止日的 `matched_codes` |
| 省略精简选项 | 返回完整范围、逐项值、截止日匹配、历史事件及路径明细 |

精简输出仍计算完整范围。两个精简选项同传时以 `--counts-only` 为准。`--sync` 用于执行前补数，可和精简选项一起使用。校验时单独使用 `--check`。若本机缺少有效交易日历或全市场名单，先处理明确的数据错误，不能据此判定零匹配。

### 用一次查询的匹配名单继续研究

```bash
kan program --example peers --event "rank >= 80 and spread > 0" > peers.json
kan program peers.json --from-result result.json --summary
```

`--from-result` 可读取 `kan trend` 或 `kan program` 的完整结果或摘要。新程序须使用默认范围 `all`。只沿用上次截止日匹配的代码，日期、板块和条件仍取新程序。若上次没有匹配，或只有计数，命令会停止。程序与结果至多一个从标准输入读取。

这种复查回答的是「这批股票过去怎样变化」。按今天的匹配名单回看会引入样本选择偏差，行业和范围对照的分母也随之改变。

## 写一份程序

以下例子逐日检查「此前三个交易日内出现过收盘高于开盘，今天收盘低于开盘」。同时记录近三日均额与此前五日均额之比，便于核查成交额变化。可将整段 JSON 粘贴到网页「编辑程序 JSON」，再点「校验并应用」。

```json
{
  "title": "开收盘先后关系与成交额",
  "universe": "all",
  "lookback_days": 30,
  "sample_policy": "every",
  "metrics": {
    "均额比": {"field": "amount_mean_ratio", "window": 3, "secondary": 5}
  },
  "rules": {
    "收高": "close > open",
    "收低": "close < open",
    "前期收高天数": "lag(count(收高, 3), 1)"
  },
  "event": "then(收高, 收低, 3)",
  "paths": {"windows": [1, 5], "drawdown_pct": 5}
}
```

这里 `前期收高天数` 能逐日核对 `then` 的前半段。`均额比` 只展示在 `values`，其缺失不影响此事件。若问题还要求近三日均额低于此前五日，可以将 `event` 改成 `then(收高, 收低, 3) and 均额比 < 1`，此时缺少均额比会使事件无法判断。

### 范围和日期

- `universe` 默认 `all`。`personal` 合并本机自选、持仓和个人列表中未排除的成员。`codes` 搭配 `codes` 数组，使用六位证券代码，最多 10,000 项。`industries` 和 `boards` 进一步限定范围。板块填 `main`、`chinext`、`star` 或 `bse`，多选取并集。
- `exclude_st` 默认关闭，打开后按当前上市简称排除 ST 和退市标记。历史统计沿用运行时的成员、名称和行业归属，存在存续偏差。缩小范围也会改变中位数和百分位的参照组。
- `as_of` 填已收盘交易日，格式为 `YYYY-MM-DD`，省略时取最近已收盘交易日。`lookback_days` 为含截止日的 1–252 个交易日，默认 60。计算会按指标和公式向前多读必要历史。比较过去的值用 `lag`，不传 `compare_to`。
- `metrics` 和 `rules` 各最多 32 项。名称可以用中文，须为合法标识符，长度不超过 64，不能以下划线开头、重名或使用关键字、内置日线名和函数名。规则可引用其他规则，禁止循环引用。每条公式最多 1,024 个字符和 128 个语法节点，嵌套公式最多向前回看 1,080 个交易日。

### 指标与计算窗口

直接引用 `open`、`high`、`low`、`close`、`volume`。其他指标在 `metrics` 中命名，填写 `field` 及所需的 `window`、`secondary`。这些指标与[趋势筛选](trend-research.md)共用定义。形态距离 `shape_distance` 需要指定参照，请在形态搜索中使用。

下表的 N、M 分别对应 `window`、`secondary`，均为 2–360 个交易日。价格使用同一复权基准。百分数以 5 表示 5%，倍数以 1 表示相等。

| 指标 | 实际比较对象 |
|---|---|
| `amount_yi`、`amount_mean_yi` | 当日成交额和含当日的 N 日平均成交额，单位亿元。当日值不填窗口 |
| `amount_peak_ratio` | N 日内成交额最大值除以中位数 |
| `amount_mean_ratio`、`volume_mean_ratio` | 最近 N 日均值除以紧邻此前 M 日均值，共 N+M 日，窗口不重叠 |
| `up_down_volume_ratio` | 最近 N 次收盘变化中，上涨日均量除以下跌日均量。需要 N+1 个收盘和 N 日成交量，平盘不入组，缺任一组则未知 |
| `prior_high_gap_pct` | 收盘相对**此前** N 日最高价的变化百分比。排除今天的最高价，正数代表收盘已超过此前高点 |
| `high_distance_pct`、`low_distance_pct` | 收盘相对**含今天**的 N 日最高价、最低价的变化百分比 |
| `higher_high_days`、`higher_low_days` | 最近 N 次日间比较中，最高价或最低价严格高于前一日的次数 |
| `range_pct` | N 日最高价相对最低价的变化百分比 |
| `volatility_pct` | N 个连续日收盘涨跌幅的样本标准差，分母为 N−1，未年化 |
| `ma_gap_abs_pct` | N 日与 M 日收盘均价差的绝对值除以 M 日均价，按百分数表示。两条均线都截至当天，窗口须不同 |

成交额取自同日原始行情，千元除以 100,000 得亿元。逐股文件单位不可核实时，即使有金额数字也不直接使用。连续天数只能确定下界时，程序将该值记为未知。

### 组合公式

`rules` 可产生数值或条件，最终 `event` 必须是条件。可用有限数字、括号、`+ - * /`、`> >= < <= == !=` 和 `and or not`。例如 `0 < 均额比 < 1` 是条件，`均额比 - 1` 是数值。只允许目录内的函数，不执行任意 Python 代码。

下表中 `x`、`y` 为数值，`a`、`b` 为条件，`n` 必须是 1–360 的整数常量。除特别说明外，最近 n 日都含当天。

| 函数 | 规则 |
|---|---|
| `lag(x,n)`、`lag(b,n)` | 取 n 个交易日前的数值或条件，返回原类型 |
| `count(b,n)`、`every(b,n)`、`any_of(b,n)` | 分别给出成立天数、是否每天成立、是否至少一天成立 |
| `since(b,n)` | 窗口内最近一次成立距今的交易日数，今天成立记 0，窗口内从未成立记未知 |
| `then(a,b,n)` | 今天 b 成立，且**此前** n 个交易日内至少一天 a 成立。只在今天发生 a 不算 |
| `cross_above(x,y)`、`cross_below(x,y)` | 昨日 x ≤ y 且今日 x > y，或昨日 x ≥ y 且今日 x < y |
| `mean(x,n)`、`lowest(x,n)`、`highest(x,n)`、`abs(x)` | 滚动均值、最低值、最高值及单值绝对值 |
| `scope_excess(x)`、`industry_excess(x)` | 从当日值减去范围内有效成员或范围内同行业有效成员的中位数 |
| `scope_percentile(x)`、`industry_percentile(x)` | 同一参照组内升序排名，并列取平均秩。百分位为（秩 − 1）÷（有效成员数 − 1）× 100 |
| `index_return(n)` | 指定 `benchmark`，例如 `000300.SH`。用连续 n+1 个指数收盘点计算 n 日涨跌幅，单位 % |

一个程序可包含 16 种不同的横截面对照。横截面按每一天的有效成员单独计算，包含当日有效的自身，少于两只时无法比较。行业归属缺失的成员无法做行业对照。`peer_counts` 按函数表达式列出当日有效数。两项涨跌幅直接相减的单位是百分点。

滚动窗口要求连续完整，缺失日不压缩、不按零填充。缺少依赖、除数为零或计算结果非有限时记为未知。逻辑组合也保留未知，例如 `a or b` 中即使 a 成立，只要 b 未知，整项仍未知。输出用 `null` 表示缺值。

## 读懂结果

### 今天匹配了多少，历史发生了多少次

完整结果的 `current` 是截止日全部匹配，`events` 是按规则采样的历史明细。两者都给出日期、代码、收盘价、指标与命名公式的 `values`。先读 `coverage`，再解释空结果。

| 字段 | 怎样核对 |
|---|---|
| `total`、`excluded_st` | 截止日实际范围与另列的排除数。`total = 0` 时先检查范围 |
| `evaluated`、`matched`、`missing` | `total = evaluated + missing`。只有 `evaluated − matched` 是明确不符合的数量 |
| `historical_total`、`historical_evaluated`、`historical_matched` | 按股票与交易日组成的样本逐个统计。后两项分别为可判断数、采样前成立数 |
| `events` | 采样后的事件总数。明细按日期从新到旧，同日按代码升序。`detail_limit` 默认 200，可设 1–5,000。`truncated` 为真表示只显示部分明细，汇总仍用全部事件 |

例如共 100 只股票，80 只可判断，匹配 0 只，结论是 80 只明确未匹配，另有 20 只未知。若 0 只可判断，应先检查日历、行情覆盖、指标窗口及所需指数或行业资料。

`sample_policy` 按证券分别采样，始终不改变 `current`。

- `first` 为默认值，仅记录前一交易日明确不成立、今日成立的日期。前日未知时不能确认这次开始。一次连续成立只采首日，同一证券可以出现多次。
- `every` 记录每个成立日，连续成立会产生多条事件。
- `non_overlapping` 必须提供 `paths.windows`。从早到晚保留一次成立后，跳过最长窗口内的其余成立日。例如窗口为 5 和 10，下一次最早可在第 11 个交易日入样。

### 事件之后怎样变化

`paths` 可省略。启用时，`windows` 传 1–8 个长度，每个长度为 1–120 个交易日。事件收盘为第 0 日，后续观察从第 1 日开始，最多看到 `as_of`。同一事件的短窗口可能已经完整，长窗口仍在等待。

| 逐条路径 | 含义 |
|---|---|
| `status`、`observed_days` | `complete` 已满窗口，`pending` 截止日尚未走完，`missing` 中途遇到行情缺口。只统计从事件起连续可见的天数，首个缺口见 `missing_date` |
| `return_pct`、`high`、`low` | 完整窗口的期末收盘变化、期间最高价与最低价。极值按日内高低价计算，重复出现保留首次，同时列出该日收盘 |
| `rise`、`fall` | 首次收盘相对事件收盘达到 `rise_pct` 或 `fall_pct` 的日期 |
| `drawdown` | 首次收盘从含事件日在内的收盘峰值回撤达到 `drawdown_pct` 的日期，列出此前峰值和实际负向变化 |
| `first_below`、`recovery` | 首次收盘低于事件收盘，及此后首次收盘回到或超过事件收盘。`recovery_days` 从首次跌破日算起 |
| `repeat`、`repeat_known` | 条件首次再次成立，按逐日判断核对。若重现之前有条件未知的日期，就无法确认首次重现 |

三个可选阈值都填正百分数，下跌与回撤幅度还须小于 100。首次触发以收盘为准，不推断日内顺序。未走完整的路径可以显示已经发生的首次触发，但不进入汇总比例。

`summaries` 每个窗口独立统计，满足 `total = complete + pending + missing`。期末变化均值、中位数、正变化比例及高低点均值只使用完整样本。收复比例的分母是完整且曾跌破的样本，重现比例的分母是完整且能判断首次重现的样本。查看各项 `count`、`denominator` 和 `ratio_pct`，分母为零时比例为 `null`。触发天数的均值和中位数只统计发生了该项的事件。

## Python、MCP 和本机接口

```python
from pathlib import Path
from kan.api import ResearchProgram, run_program

program = ResearchProgram.model_validate_json(Path("program.json").read_text(encoding="utf-8"))
result = run_program(program)
print(result.coverage)
```

- Python 用 `run_program(program, sync=True)` 显式补数。`ResearchProgram.model_validate_json` 只校验输入。
- MCP `kan_program` 传 `{}` 查看程序目录。传 `{"program":{"event":"close > open"},"check":true}` 只校验。执行时将 `check` 替换为 `counts_only` 或 `summary` 可精简输出，显式传 `sync: true` 才补数。
- 已授权的本机网页使用 `GET /api/v1/programs/examples` 获取示例，`POST /api/v1/programs/validate` 直接接收程序，`POST /api/v1/programs/run` 接收 `program` 对象和可选的 `sync` 布尔值。

同一程序重跑时，行情修订、名单和分类变化都可能改变结果。历史统计只描述给定范围和样本内发生的事实，历史价格不预示未来，不构成投资建议。
