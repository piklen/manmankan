# 研究程序

**此前 5 日内曾有收盘价高于前 20 日最高价，今天收盘回落且近两日均量减小，这种情况发生过几次？每次之后的 5 日、10 日、20 日分别发生了什么？**

用研究程序把这类问题拆成可核对的指标、公式和事件。程序只执行你填写的条件，模板中的 `event` 留空，没有默认策略。文中的日期、阈值和代码用于演示语法。

| 想做什么 | 从这里开始 |
|---|---|
| 在网页查看一次匹配 | [在网页上复查一次事件](#在网页上复查一次事件) |
| 交给 AI 执行、检查缺少哪些数据 | [命令行与 AI](#命令行与-ai) |
| 找出条件的贡献、重复与反例 | [条件贡献与落选追溯](condition-audit.md)、[从已有筛选转换](trend-audit.md) |
| 比较多只股票的走势、行业、产业链 | [走势与同行](profiles.md)、[风格与题材](segments.md) |
| 按日验证变量关系、查相似走势 | [因子验证](factor-study.md)、[相似案例](similar.md) |
| 追溯多批分组、理由和披露日期 | [原池与分组](cohorts.md)、[财务与事件](dossier.md) |
| 保存实验版本、重读证据或复算 | [结果复查](replay.md) |
| 定义自己的事件、按条件取值或排序 | [写一份程序](#写一份程序)、[组合公式](#组合公式) |
| 对比多种条件、按事件日分组 | [对照与分组](#对照与分组) |
| 核对哪天新增、持续或退出，并追踪当天名单 | [逐日变化](#逐日变化) |
| 判断零匹配、缺口和统计分母 | [读懂结果](#读懂结果) |
| 保持两次计算的股票池和行业归属一致 | [固定研究范围](#固定研究范围) |
| 还原历史股票范围和行业 | [历史时点名册](historical-scope.md) |
| 按市场环境比较多组参数，单独留出验证时间 | [环境、参数与敏感性](parameter-research.md) |
| 合并财报、资金、估值和周月、分钟走势 | [附加研究输入](research-inputs.md) |
| 核对成交限制和费用 | [历史成交模拟](execution.md) |
| 查原名单后来的变化 | [追踪原名单](#追踪原名单) |

## 在网页上复查一次事件

已有 AI 留下的结果时，进入「我的研究 → 研究程序 → 本机研究」打开记录。也可以「导入 JSON」或「粘贴 JSON」读取一份程序或完整结果。点「编辑程序」核对条件。详见[结果复查](replay.md#在网页接着看)。

从头研究时，可以在「条件贡献与反例」中点选「收盘高于开盘」填写基础事件，也可以手写公式。要复查本文开头的问题，按以下步骤操作。

1. 运行 `kan` 打开本机网页，进入「我的研究 → 研究程序」页面（`/studies/program`），查看全部示例，选择「突破后缩量回落」。选择示例只载入计算步骤。填写间隔交易日数，例如上面的问题填 5。
2. 设定股票范围、截止日与历史范围。展开「编辑指标与公式」，查看 `gap`、`vol` 和两步条件。近两日均量的对照组是紧邻此前的 5 日。
3. 需要历史名册、市场和财务变量、多个周期、参数实验或费用时，展开「市场、财务与研究实验」。新增变量后，在事件条件或计算步骤中使用其名称。输入、费用和时间口径见上表。
4. 需要比较不同条件时，展开「对照、分组与逐股核查」。点「校验程序」检查名称、参数和公式，再点「检查数据」查看所需资料。点「运行程序」时默认只用本机资料。勾选「本次联网补齐缺失行情」会按需访问已配置的数据源。
5. 先看可判断的股票数，再查历史事件。点开一行，核对当天的分项数值、公式和后续路径。点「查看当日日线」检查价格。用「下载程序」保留输入，下次通过「导入 JSON」载入。

扩展研究采用同一程序文件。按日期变化的 `historical_scope` 与采用单一名册的 `frozen_scope` 互斥。历史结果中的 `scope_codes` 只列截止日范围，过去的事件可能涉及已退出成员。完整结果中的 `scope_daily` 给出每日范围数量，`market` 列出每日市场变量与有效分母。主结果和原名单追踪均采用第一组参数，其他组合见 `sweep.trials`。

程序保存问题和参数。用「下载结果」保留当次的 `as_of`、`first_date`、`scope_codes`、`coverage` 和 `warnings`。程序文件和结果都可能包含私人股票代码，分享前请检查内容。

## 一次计算，按需取证

专项可以在同一份 `analysis` 中组合，使用同一轮读入的日线、公式和股票范围。网页从「专项分析」选择一项或多项。开关 `analysis.only: true` 保留截止日名单、采样和专项本身的窗口，跳过主事件历史明细和路径汇总。此时请用 `coverage.events` 查入样数。需要主事件路径阈值、独立条件对照、分组、共同样本、成交模拟、参数实验或导出全部主事件时关闭该开关。

| 想要的内容 | 输入位置 | `--report` 或 MCP `view` |
|---|---|---|
| 各条件的影响与组间重复 | `analysis.audit` | `audit` 省略逐股追溯 |
| 符合指定条件的反例 | `analysis.audit.trace` | `trace` 仅逐例证据 |
| 走势、行业广度和多股对照 | `analysis.profiles` | `profiles` |
| 因子分组、日度相关和验证期 | `analysis.factors` | `factors` 包含请求的逐日表 |
| 参照和邻近案例 | `analysis.similar` | `similar` |
| 题材、产业链或风格的交叉分组 | `analysis.segments` | `segments` 包含请求的逐日表 |
| 每天的命中、入样和变化数量 | `analysis.timeline` | `timeline` |
| 一并查看以上各项 | `analysis` | `analysis` 省略逐日代码及因子、风格的逐日明细 |

单项输出保留日期、覆盖、提示和 `analysis` 下的目标部分。它控制返回量，不改变计算。用 `kan program --schema --report trace` 可以单独查输入。CLI 按需追加 `--counts-only` 省略名单和逐股证据，不能与 `trace` 同用。`--summary` 和 `--report` 分开用。需要事后展开证据时加 `--save-run 新文件.json`，然后用 [kan replay](replay.md) 读取。

## 命令行与 AI

默认导出的模板留空 `event`。手动填写条件或在导出时传入 `--event`，变量和窗口均可修改。`pullback` 展示先后关系，`peers` 比较原范围与同行业，`index` 比较个股和指数在同一窗口的变化。

```bash
kan program --examples
kan program --example peers --event "rank >= 80 and spread > 0" | kan program - --check
kan program --example pullback --event "then(breakout, pullback, 5)" > program.json
kan program program.json --check
kan program program.json --plan
kan program program.json --brief --save-run run.json
kan replay run.json --page current --limit 5
kan program program.json --counts-only
kan program program.json --summary
kan program program.json > result.json
```

| 操作 | 行为 |
|---|---|
| `kan program - --check` | 用 `-` 读取标准输入。只校验程序，不读取行情，不补数 |
| `kan program study.json --timeline` | 本次开启逐日变化，保留程序中的其他分析设置，无需改写文件 |
| `kan program program.json --plan` | 用本机交易日历推算所需日期，预检缓存，不执行事件计算或联网同步 |
| `kan program --example index --event "cross_above(spread, 0)" > index.json` | 导出指数对照示例。首次需要补齐基准时可运行 `kan program index.json --sync` |
| `kan program --schema` | 查看程序文件的 JSON Schema |
| `kan schema --section program --format json` | 查看程序结构、内置变量、函数、运算符和示例 |
| `kan schema --section metrics --format json` | 读取可用指标、单位、窗口和定义 |
| `--brief` | 只看口径、覆盖、关键统计和最多 5 个命中代码。原始范围和明细请另用 `--save-run` 保留 |
| `--to-web` | 把完整结果保存在「本机研究」，返回概览与保存编号 |
| `--counts-only` | 返回日期、覆盖、分组对照、路径统计及提示，省略代码名单与逐股核查 |
| `--summary` | 在统计结果上保留截止日的 `matched_codes`、对照名单和指定代码核查 |
| 省略精简选项 | 返回完整范围、逐项值、截止日匹配、历史事件及路径明细 |

精简输出仍计算完整范围。`--summary` 和 `--counts-only` 同传时只返回计数版。`--brief` 与 `--to-web` 均输出概览，不与 `--summary`、`--counts-only` 或 `--report` 组合。校验和预检分开执行，均不能搭配同步、精简或逐行导出选项。只有执行时传 `--sync` 才会补数，例如 `kan program program.json --sync --summary`。

### 预检数据

`--plan` 返回实际截止日 `as_of`、最早允许入样日 `first_date` 和允许入样的交易日数 `sample_days`。公式向前需要的交易日数见 `formula_history`，基础指标预留的行情根数见 `metric_bars`。默认采样还要核对前一交易日。举例，计算 20 日涨跌幅须有 21 个收盘价，若公式再取 3 日前的值，就要继续向前取 3 日。

逐项查看 `sources` 中的日期范围、`sessions` 和 `missing_dates`。原始日线核对文件与相邻报价，事件截面按文件检查，市值与换手率检查所需列，基准逐日检查收盘，ETF 另查当日复权因子。单股停牌、个别字段缺失或文件损坏仍可能影响实际覆盖。全市场截面缺少时也可能有可用的逐股缓存。

若本机缺少有效交易日历或全市场名单，先在数据页更新或显式同步。预检无法替代运行时的股票名单、行业归属和逐股有效性检查。

### 复权连续性

每对相邻有效报价应满足「上次收盘 × 上次因子 ≈ 本次昨收 × 本次因子」。没有昨收时用收盘与涨跌幅反推。报价中断但市场截面连续时，复牌与上次有效报价核对。只有因子的日期不当成交日。上市首日没有可比前值。整张市场截面缺失时中断核对，先补缺再查相邻报价。

价格按分、因子按四位小数考虑舍入。超出舍入差且折算偏差仍在昨收的 0.1% 以内时，预检单列小偏差次数，保留原值。精确门槛附近仍可能敏感。偏差更大或因子变化缺少独立依据时，预检列出 `daily+adj_factor/continuity` 的两端日期，运行暂停给出受影响范围。比较的是昨收的一致性，真实涨跌不设上限。

`--check` 只校验定义，`--plan` 只读本地。显式 `--sync` 先补缺，再对冲突证券在本次窗口（含预热）重取日线与因子。按代码或日期选择请求较少的方式。整批核对后才发布复查索引并重新计算派生值。首次采集的 Parquet 和旧研究结果保留。自动复查只替换已有证券日的价格和因子，不顺带改动成交量额或引入新行。扩大窗口重新核对新边界，旧结果用 [replay](replay.md) 查看或复算。上游同批数据仍矛盾时不会推测正确值。

### 固定研究范围

要检验改一条公式有什么影响，先固定两次计算使用的研究范围。网页点击「固定范围」，核对数量和保存时间，再点「下载程序」。下次可导入同一文件，修改公式或指定另一天。范围变化时点「解除固定」，再重新选择。

```bash
kan program program.json --freeze-scope > fixed.json
kan program fixed.json --summary
```

- 在运行前使用本机目录。保留范围筛选后的**全部成员**、简称、行业、排除 ST 数和当次截止日，包含不符合事件条件的股票，便于保留排名和行业统计的原始范围。公式需要的有效分母仍取决于当日资料。
- 固定操作只读，不联网。需要更新目录时先在数据页完成。固定后的程序即使用 `--sync` 补行情也不会换成新目录。可修改公式与截止日。要调整股票池、板块、行业、ST 排除条件或通过 `--from-result` 复筛，先移除 `frozen_scope`。
- `captured_at` 表示保存本机目录的时间。固定范围无法恢复历史当日的成分，也不会保存价量、事件或基准序列。数据修订及缺口补齐可能改变计算。请另存结果，注意程序文件中含有完整成员与简称。
- 只跟踪当时**命中**的股票用 [追踪原名单](#追踪原名单)。仅凭一份过去的命中名单不能还原原来的研究范围。

### 导出全部主事件

```bash
kan program program.json --events-jsonl events.jsonl --summary > summary.json
```

`events.jsonl` 每行是一条主事件，按**股票代码升序，同一代码按日期升序**写入。导出覆盖全部入样的主事件，不受 `detail_offset` 和 `detail_limit` 影响，不混入独立对照的事件。使用已有目录下的新文件名，不能传 `-` 或覆盖已有文件。

标准输出仍是本次查询结果，上例保存为 `summary.json`。核对行数时用 `coverage.events`。即使标准输出选择 `--counts-only`，单独导出的事件文件仍包含代码与逐项值。追踪名单请保留完整结果或摘要 JSON。

### 用一次查询的匹配名单继续研究

```bash
kan program --example peers --event "rank >= 80 and spread > 0" > peers.json
kan program peers.json --from-result result.json --summary
```

`--from-result` 可读取 `kan trend`、`kan program` 或 `kan experiment` 的完整结果或摘要。新程序须使用默认范围 `all`。只沿用上次截止日匹配的代码，日期、板块和条件仍取新程序。若上次没有匹配，或只有计数，命令会停止。程序与结果至多一个从标准输入读取。

使用 `kan program study.json --from-result result.json --from-group 收低 --summary` 可以只沿用「收低」步骤的命中代码。组名必须和原结果完全一致。由 `kan experiment` 输出的结果必须指定组名，由 `kan program` 输出时不传组名代表主事件，由 `kan trend` 输出时没有可选分组。核对统计时不要把分组的事件明细误当作截止日名单。

这种复查回答的是「这批股票过去怎样变化」。按今天的匹配名单回看会引入样本选择偏差，行业和范围对照的分母也随之改变。

## 写一份程序

以下例子逐日检查「此前三个交易日内出现过收盘高于开盘，今天收盘低于开盘」。同时记录近三日均额与此前五日均额之比，便于核查成交额变化。把整段 JSON 粘贴到网页「编辑程序 JSON」，点「校验并应用」。也可以保存为 `study.json`，运行 `kan program study.json --check`。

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
  "paths": {"windows": [1, 5], "drawdown_pct": 5},
  "analysis": {
    "compare": ["收低"],
    "breakdown": {"metric": "均额比", "cuts": [0.8, 1]},
    "common_windows": true,
    "explain": ["000001"]
  }
}
```

这里 `前期收高天数` 能逐日核对 `then` 的前半段。`均额比` 只展示在 `values`，其缺失不影响此事件。若问题还要求近三日均额低于此前五日，可以将 `event` 改成 `then(收高, 收低, 3) and 均额比 < 1`，此时缺少均额比会使事件无法判断。

### 范围和日期

- `universe` 默认 `all`。`personal` 合并本机自选、持仓和个人列表中未排除的成员。`codes` 搭配 `codes` 数组，使用六位证券代码，最多 10,000 项。`industries` 和 `boards` 进一步限定范围。板块填 `main`、`chinext`、`star` 或 `bse`，多选取并集。
- `exclude_st` 默认关闭，打开后按当前上市简称排除 ST 和退市标记。无法核实名称的股票保留在范围内，条件记为未知。历史统计沿用运行时的成员、名称和行业归属，存在存续偏差。缩小范围也会改变中位数和百分位的参照组。
- `as_of` 填已收盘交易日，格式为 `YYYY-MM-DD`，省略时取最近已收盘交易日。`lookback_days` 为含截止日的 1–1,260 个交易日，默认 60。计算会按指标和公式向前多读必要历史。比较过去的值用 `lag`，不传 `compare_to`。
- `analysis.sample_dates` 可指定最多 1,260 个历史入样日，必须是本次历史范围内的交易日。留空时整个历史范围都可入样。这只限制事件起点，不压缩时间轴。前一交易日、后续路径和截止日匹配仍按完整日历核对。
- `metrics` 和 `rules` 各最多 32 项。名称可以用中文，须为合法标识符，长度不超过 64，不能以下划线开头、重名或使用关键字、内置日线名和函数名。规则可引用其他规则，禁止循环引用。每条公式最多 1,024 个字符和 128 个语法节点，嵌套公式最多向前回看 1,080 个交易日。

### 指标与计算窗口

**价格基准**。普通日线程序沿用截止日复权基准。启用 `historical_scope`、`market`、`inputs`、`sweep` 或 `execution` 时需要每日原始行情及同日复权因子截面。回看超过一天且启用条件贡献、因子验证、风格与题材或历史相似案例时同样如此。原始截面有缺口时请用 `--plan` 核对。

逐日模式中，开高低收按各自当日原价判断，日线均价和前期周月价格按信号日因子换算，防止未来拆分改变早期价格门槛。直接跨日运算如 `lag(close, 1)` 与 `mean(close, 5)` 包含原价除权缺口。复权变化请使用 `metrics` 的 `change_pct`、`return_pct` 和 `ma_close`。事件后的路径使用复权变化，展示价按事件日基准换算。比较两份程序时保持价格基准一致。

直接引用 `open`、`high`、`low`、`close`、`volume`。其他指标在 `metrics` 中命名，填写 `field` 及所需的 `window`、`secondary`。这些指标与[趋势筛选](trend-research.md)共用定义。形态距离 `shape_distance` 需要指定参照，请在形态搜索中使用。

下表的 N、M 分别对应 `window`、`secondary`，均为 2–360 个交易日。内置日线价格指标在相同复权尺度上计算。百分数以 5 表示 5%，倍数以 1 表示相等。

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

`rules` 可产生数值或条件，最终 `event` 必须是条件。可用有限数字、括号、`+ - * /`、`> >= < <= == !=` 和 `and or not`。例如 `0 < 均额比 < 1` 是条件，`均额比 - 1` 是数值。只允许目录内的函数，不执行任意 Python 代码。比较、跨越和数值分组使用相对容差 `1e-12` 消除浮点尾差，缺失值保持未知。

下表中 `x`、`y` 为数值，`a`、`b` 为条件，`n` 必须是 1–360 的整数常量。`stdev`、`corr`、`percentile` 至少需要 2 日。除特别说明外，最近 n 日都含当天。

#### 时序与条件

| 函数 | 规则 |
|---|---|
| `lag(x,n)`、`lag(b,n)` | 取 n 个交易日前的数值或条件，返回原类型 |
| `count(b,n)`、`every(b,n)`、`any_of(b,n)` | 分别给出成立天数、是否每天成立、是否至少一天成立 |
| `since(b,n)` | 窗口内最近一次成立距今的交易日数，今天成立记 0，窗口内从未成立记未知 |
| `then(a,b,n)` | 今天 b 成立，且**此前** n 个交易日内至少一天 a 成立。只在今天发生 a 不算 |
| `cross_above(x,y)`、`cross_below(x,y)` | 昨日 x ≤ y 且今日 x > y，或昨日 x ≥ y 且今日 x < y |
| `where(b,x,y)` | b 成立取 x，不成立取 y。条件未知则结果未知，未被选中的数值缺失不影响结果 |
| `value_when(x,b,n)` | 最近 n 日内最后一次 b 成立时的 x。要求整个窗口的 b 可判断。没有一次成立或最近那次的 x 缺失时记未知 |

例如 `sum_of(where(close > open, volume, 0), 5)` 汇总近五日收盘高于开盘的日子里的成交量。`value_when(high, close > open, 5)` 取最近一次收盘高于开盘那天的最高价。若不想包含今天，用 `lag(value_when(high, close > open, 5), 1)`。

#### 数值和窗口

| 函数 | 规则 |
|---|---|
| `mean(x,n)`、`median(x,n)`、`sum_of(x,n)` | 最近 n 日的算术平均、中位数或合计 |
| `lowest(x,n)`、`highest(x,n)`、`abs(x)` | 最近 n 日最低值、最高值及单值绝对值 |
| `stdev(x,n)`、`corr(x,y,n)` | 样本标准差和皮尔逊相关系数。相关系数用逐日配对的 n 组值，任一序列恒定时记未知 |
| `percentile(x,n)` | 今天的 x 在自身最近 n 日的升序百分位，范围 0–100，并列取平均秩 |
| `atr(n)` | 逐日计算「当日最高与昨收的较大值」减去「当日最低与昨收的较小值」，再取 n 日算术平均。单位为价格，需 n+1 日行情 |
| `index_return(n)` | 仅用于指数基准，例如 `000300.SH`，计算 n 日收盘涨跌幅，单位 % |
| `etf_return(n)` | 仅用于 `ETF:` 开头的基金基准，例如 `ETF:510300.SH`，计算 n 日复权收盘涨跌幅，单位 % |

#### 指数与 ETF 基准

主事件的后续路径指定一个 `benchmark`。多指数环境可在 `market` 中分别指定。两种基准都要求连续 n+1 个交易日资料齐全。指数使用 TuShare [指数日线](https://tushare.pro/document/2?doc_id=95)的收盘点位。ETF 使用 [ETF 日线](https://tushare.pro/document/2?doc_id=127)的收盘价乘同日[基金复权因子](https://tushare.pro/document/2?doc_id=199)，再比较期末与期初的比值。任一天缺少必要数据时，相应窗口记未知。

例如，要核对个股与 ETF 同期变化方向是否相反，可将下面的程序保存为 `fund.json`，运行 `kan program fund.json --plan` 检查 `fund_daily` 和 `fund_adj` 的覆盖。若只想在事件发生后计算相对变化，设置 `benchmark` 和 `paths` 即可，公式中可以不引用基准。

```json
{
  "benchmark": "ETF:510300.SH",
  "metrics": {"个股变化": {"field": "return_pct", "window": 5}},
  "rules": {"基金变化": "etf_return(5)"},
  "event": "个股变化 * 基金变化 < 0",
  "paths": {"windows": [1, 5]}
}
```

#### 同日成员对照

`scope_` 比较当天所选范围，`industry_` 进一步限定为范围内的同行业成员。行业归属缺失时无法做行业对照。每个程序最多 16 种不同的横截面表达式，逐行的 `peer_counts` 按表达式列出当天的有效成员数。自身符合条件也在分母内。

| 函数 | 有效成员与结果 |
|---|---|
| `scope_share(b)`、`industry_share(b)` | 条件成立数除以可判断数，按 % 表示。5 只中 2 只成立，1 只未知，结果为 2 ÷ 4 = 50% |
| `scope_mean(x)`、`industry_mean(x)` | 同组有值的 x 的算术平均。均值和占比按组计算，再提供给组内有当日行情的成员 |
| `scope_rank(x,b)`、`industry_rank(x,b)` | 在 b 成立且 x 有值的成员内按 x 降序排。数值 9、9、5 的名次为 1、1、3。未参与排名的成员名次未知 |
| `scope_excess(x)`、`industry_excess(x)` | 当日值减去有效成员的中位数，两项涨跌幅直接相减的单位是百分点 |
| `scope_percentile(x)`、`industry_percentile(x)` | 当日值在有效成员中的升序百分位。与时间百分位同样按（平均秩 − 1）÷（有效数 − 1）× 100 计算 |

占比、均值和条件排名有一名有效成员即可计算。中位数差和同日百分位至少需要两名。有效数为零时结果未知。例如 `industry_rank(volume, close > open)` 只在收盘高于开盘且有成交量的同行业成员内排名。`percentile(volume, 20)` 则把这只股票今天的量与自身最近 20 日比较。

滚动窗口要求连续完整，缺失日不压缩、不按零填充。缺少依赖、除数为零或计算结果非有限时记为未知。逻辑组合也保留未知，例如 `a or b` 中即使 a 成立，只要 b 未知，整项仍未知。输出用 `null` 表示缺值。

## 对照与分组

回到 `study.json`。主事件要求今天收低，且前期有收高。若想知道去掉前期要求会怎样，把只含「收低」的步骤列入 `analysis.compare`。若想知道主事件中成交额变化是否不同，按事件日的 `均额比` 分组。

| 输入 | 结果中的 `analysis` | 核对方法 |
|---|---|---|
| `compare` | `comparisons` | 最多引用 12 个布尔步骤。每项在相同范围和日历上独立判断、采样并统计路径，彼此可以重叠。`overlap` 只比较截止日与主事件同时匹配的股票数 |
| `breakdown` | `groups` | 主事件入样后按 `industry`、`month`、`date` 或一个数值字段分组。各组事件数之和应等于主事件数 |
| `common_windows` | `common_summaries` | 需要 `paths`。仅保留所有窗口都完整的主事件，用同一批事件重算各窗口，便于比较期限 |
| `explain` | `explanations` | 指定最多 50 个代码，逐个核查截止日的范围、实际数值和条件。`in_scope` 区分范围外成员，`matched` 区分成立、不成立和未知，`reason` 给出原因 |

数值分组的 `metric` 可以是日线字段、命名指标或数值步骤，`cuts` 填 1–20 个严格递增的边界。上例按 `[0.8, 1]` 划为小于 0.8、从 0.8 到小于 1、至少 1，缺值另列。等于边界归右组。只显示实际有事件的组。对照与分组都沿用原范围算出的指标和横截面数值。

## 逐日变化

假设上一个交易日有 100 只命中，今天仍有 100 只。两天可以是同一批，也可能有 40 只退出、另 40 只新增。在「对照、分组与逐股核查」勾选「逐日变化」，运行后打开同名页签，点选日期和分组。点击股票在某一天的状态可查当日日线。

也可以给自己的程序加上 `"analysis": {"timeline": true}`。下面用「收盘高于开盘」示范如何核对最近 10 个交易日。

```json
{
  "as_of": "2026-12-11",
  "lookback_days": 10,
  "event": "close > open",
  "analysis": {"timeline": true}
}
```

将上面的程序保存为 `days.json`，用完整输出保留全部逐日名单。

```bash
kan program days.json --plan
kan program days.json > days-result.json
kan follow days-result.json --from-day 2026-12-08 --from-change exited --as-of 2026-12-11 --windows 1,3,5
```

`analysis.timeline` 按交易日从早到晚列出主条件的结果。参数实验使用第一组参数。当天范围 `total` 等于可判断 `evaluated` 加未知 `missing`。命中占比 `matched_pct` 以可判断数为分母，分母为零时为 `null`。两天都能判断的数量另见 `changes.comparable`。

| 前一交易日 → 当日 | 变化计数 | 完整结果中的股票代码 |
|---|---|---|
| 未命中 → 命中 | `changes.entered` | `codes.entered` |
| 命中 → 命中 | `changes.continued` | `codes.continued` |
| 命中 → 未命中 | `changes.exited` | `codes.exited` |
| 未知 → 命中、命中 → 未知 | `changes.previous_unknown`、`changes.current_unknown` | `codes.previous_unknown`、`codes.current_unknown` |
| 范围外 → 命中、命中 → 范围外 | `changes.joined`、`changes.left` | `codes.joined`、`codes.left` |

当日命中数是新增、持续、前日未知后命中、进入范围后命中四项之和。第一天也会尝试与窗口之前的交易日比较，预检和同步包含所需的前日资料。若日历中没有前一日，`previous_date` 与 `changes` 均为空，当日命中代码单列于 `codes.baseline`。

所有研究日都显示，包括没有命中或不允许采样的交易日。`eligible` 表示当日是否允许入样，`events` 是采样后的事件数。按日期分组的 `analysis.groups` 只统计已入样事件。逐日表不受事件明细分页影响。

网页可按代码或简称查找。`analysis.timeline_names` 用当前或固定目录的简称。历史范围下，检索用的简称统一取截止日仍在范围内的成员，缺少简称时只显示代码，条件及进出范围仍按各日名册判断。`--counts-only` 和 `--summary` 保留逐日统计，均省略逐日代码与检索用的简称。完整结果可能包含大量私人代码，请留意文件大小与分享范围。

在当日命中、新增、持续或退出组点击「追踪这组」，网页将整组代码和所选日期带到追踪页。代码搜索和分页只影响显示。核对窗口并点「运行追踪」后才读取后续行情。也可在「追踪原名单」导入完整结果，选「名单日期」和「名单变化」。命令行的 `--from-day` 默认取当天全部命中，`--from-change` 可选 `matched`、`entered`、`continued` 或 `exited`。**退出组以明确不再符合条件的当天收盘为起点**。日期选择只适用于主事件，不能与 `--from-group` 合用。

## 读懂结果

同一次研究先看 `coverage.historical_total`（入样范围内股日）、`historical_quoted`（有有效日线）、`historical_evaluated`（条件可判）、`historical_matched`（成立）与 `events`（实际入样）。然后逐窗口看 `summaries` 的价格路径和 `execution` 的模拟成交。后者区分完整、受阻、缺证据和未到期，`missing_dates` 列出首个缺证据端点涉及的日期。指标预热、首次事件、非重叠采样、逐日范围和未来路径共用一条时间轴，跨年不重置。

### 今天匹配了多少，历史发生了多少次

完整结果的 `current` 是截止日全部匹配，`events` 是按规则采样的历史明细。两者都给出日期、代码、收盘价、指标与命名公式的 `values`。先读 `coverage`，再解释空结果。

| 字段 | 怎样核对 |
|---|---|
| `total`、`excluded_st` | 截止日实际范围与另列的排除数。`total = 0` 时先检查范围 |
| `evaluated`、`matched`、`missing` | `total = evaluated + missing`。只有 `evaluated − matched` 是明确不符合的数量 |
| `historical_total`、`historical_evaluated`、`historical_matched` | 历史总数为每个允许入样交易日的范围成员数之和。只有成员不变时才等于成员数乘交易日数。后两项分别为其中的可判断数、采样前成立数 |
| `events` | 采样后的事件总数。明细按日期从新到旧，同日按代码升序。`detail_offset` 默认跳过 0 条，`detail_limit` 默认返回 200 条，可设 1–5,000。`truncated` 为真表示本页未包含全部明细，汇总仍用全部事件 |

例如共 100 只股票，80 只可判断，匹配 0 只，结论是 80 只明确未匹配，另有 20 只未知。若 0 只可判断，应先检查日历、行情覆盖、指标窗口及所需指数或行业资料。

`sample_policy` 按证券分别采样，始终不改变 `current`。

- `first` 为默认值，仅记录前一交易日明确不成立、今日成立的日期。前日未知时不能确认这次开始。一次连续成立只采首日，同一证券可以出现多次。
- `every` 记录每个成立日，连续成立会产生多条事件。
- `non_overlapping` 必须提供 `paths.windows`。从早到晚保留一次成立后，跳过最长窗口内的其余成立日。例如窗口为 5 和 10，下一次最早可在第 11 个交易日入样。

假设一只股票在五个相邻交易日的条件依次为「不成立、成立、成立、不成立、成立」。只允许第 3 日和第 5 日入样时，`every` 采两次，`first` 只采第 5 日。第 2 日虽未入样，它仍是第 3 日的前一交易日。

### 事件之后怎样变化

`paths` 可省略。启用时，`windows` 传 1–8 个长度，每个长度为 1–120 个交易日。事件收盘为第 0 日，后续观察从第 1 日开始，最多看到 `as_of`。同一事件的短窗口可能已经完整，长窗口仍在等待。

| 逐条路径 | 含义 |
|---|---|
| `status`、`observed_days` | `complete` 已满窗口，`pending` 截止日尚未走完，`missing` 中途遇到行情缺口。只统计从事件起连续可见的天数，首个缺口见 `missing_date` |
| `return_pct`、`high`、`low` | 完整窗口的期末收盘变化、期间最高价与最低价。极值按日内高低价计算，重复出现保留首次，同时列出该日收盘 |
| `gap_pct`、`next_open_return_pct` | 前者从事件收盘到次日开盘，后者从次日开盘到窗口末日收盘。只在完整窗口且次日开盘可用时计算 |
| `benchmark_return_pct`、`excess_pct` | 传入 `benchmark` 时，计算从事件收盘到窗口末日的基准变化，以及个股变化减去基准变化的百分点差，要求同期基准资料连续完整 |
| `rise`、`fall` | 首次收盘相对事件收盘达到 `rise_pct` 或 `fall_pct` 的日期 |
| `drawdown` | 首次收盘从含事件日在内的收盘峰值回撤达到 `drawdown_pct` 的日期，列出此前峰值和实际负向变化 |
| `max_drawdown_pct` | 整个完整窗口内的最深收盘回撤，含事件日收盘，取值非正。即使没有设置回撤阈值也统计 |
| `first_below`、`recovery` | 首次收盘低于事件收盘，及此后首次收盘回到或超过事件收盘。`recovery_days` 从首次跌破日算起 |
| `repeat`、`repeat_known` | 条件首次再次成立，按逐日判断核对。若重现之前有条件未知的日期，就无法确认首次重现 |

三个可选阈值都填正百分数，下跌与回撤幅度还须小于 100。首次触发以收盘为准，不推断日内顺序。未走完整的路径可以显示已经发生的首次触发，但不进入汇总比例。

例如事件收盘 100，次日开盘 110，窗口末日收盘 121。期末变化为 21%，跳空为 10%，从次日开盘到期末为 10%。两个阶段按价格比复合，不能直接相加。若同期指数变化为 6%，超额变化为 15 个百分点。

### 统计分母

`summaries` 每个窗口独立统计，满足 `total = complete + pending + missing`。期末变化给出均值、中位数、第 10 与第 90 百分位、严格大于零的占比。分位数描述这批历史样本的分布。读每个比例前先看分母。

| 统计项 | 使用哪些事件 |
|---|---|
| 期末变化、极值均值、首次上涨、首次下跌、首次回撤、首次跌破 | 该窗口的全部完整事件 |
| `next_open`、`gap`、`max_drawdown`、`excess` | 该窗口完整且对应数值可用的事件，各项 `count` 单列。基准缺失会缩小 `excess` 的样本，个股完整路径仍保留 |
| `recovery` | 完整且曾收盘跌破事件收盘的事件。天数从首次跌破开始算 |
| `repeat` | 完整且能判断首次重现的事件。此前曾有条件未知的日期会影响这一判断 |

首次触发统计中，`count` 是发生次数，`denominator` 是上述分母。分母为零时 `ratio_pct` 为 `null`。天数均值和中位数只统计发生了该项的事件。要比较不同窗口，先用 `analysis.common_windows` 固定一批个股路径均完整的事件，再核对每项自己的有效数。

## 追踪原名单

网页进入「我的研究 → 追踪原名单」，选择此前下载的结果文件。多组条件对照需选择一组，研究程序可选择主事件或独立对照步骤。输入本次观察截止日、窗口和可选基准后，点击「运行追踪」。导入只解析文件，不执行其中的条件。若原来保存的是复查请求，请先运行该请求并下载结果。

几天后想知道当时匹配的股票怎样变化，用 `kan follow`。它默认从完整结果或 `--summary` 读取**原截止日和原匹配代码**，将原截止日作为事件日。要选其他交易日，使用上面的[逐日变化](#逐日变化)。若只想沿用代码再运行另一组条件，用 [`--from-result`](#用一次查询的匹配名单继续研究)。

```bash
kan follow result.json --windows 1,3,5 --summary
kan follow result.json --windows 5,10 --benchmark 000300.SH --drawdown-pct 5
kan follow result.json --windows 5,10 --benchmark ETF:510300.SH --counts-only
```

- 文件可以来自 `kan trend`、`kan program` 或 `kan experiment`。选择独立对照步骤或实验组时加 `--from-group 组名`，传 `-` 可读取标准输入。仅计数的结果、空名单、裸代码数组、逐行事件文件或与明细不一致的结果不能用于追踪。
- `--as-of` 设置本次观察截止日，省略时取最近已收盘交易日。从原事件日到本次截止日含首尾最多 252 个交易日。两者相同时，各窗口仍在等待后续日线。
- `--windows` 默认 1、3、5、10、20 日。可选 `--rise-pct`、`--fall-pct` 和 `--drawdown-pct`，沿用前述路径口径。`--sync` 显式补齐所需日线和基准资料。`--summary` 保留名单和统计，`--counts-only` 只看覆盖与统计。
- 追踪使用本次读取的行情，名称和行业来自当前目录。不会重新筛选，也不判断原条件是否再次成立。`coverage.evaluated` 只计事件日收盘有效的成员。缺少事件日行情的成员仍留在原名单和完整结果的 `rows` 内，说明原因，不改用邻近日期。各窗口再区分完整、等待和缺失。

## Python、MCP 和本机接口

```python
from pathlib import Path
from kan.api import ResearchProgram, freeze_program_scope, plan_program, run_program

program = ResearchProgram.model_validate_json(Path("program.json").read_text(encoding="utf-8"))
print(plan_program(program).sources)
fixed = freeze_program_scope(program)
result = run_program(fixed)
print(result.coverage)
```

- Python 的 `ResearchProgram.model_validate_json` 只校验输入。`plan_program` 预检本机资料。`run_program(program, sync=True)` 显式补数，`on_event` 回调可逐条接收全部主事件。追踪使用 `kan.api.FollowRequest` 和 `run_follow`。
- MCP `kan_program` 传 `{}` 查看用法和示例。传 `{"program":{"event":"close > open"},"view":"check"}` 只校验，把 `check` 换成 `plan` 只预检。`view="freeze_scope"` 返回含成员与截止日的完整程序。全市场程序较大，推荐用 CLI 保存到本机文件。
- 仅传 `program` 运行，默认读本机资料，显式传 `sync: true` 才补数。概览附有 `run_id` 时，用 [kan_replay](mcp.md#沿用同一次运行) 分页或追问。单次调用用 `view="counts"` 省略代码，`"summary"` 保留命中代码，`"full"` 返回完整结果。
- MCP `kan_follow` 直接接收原结果的 `matched_codes` 作为 `codes`、原 `as_of` 作为 `event_date`。可传 `windows`、`benchmark` 和本次的 `as_of`。本机文件路径只由 CLI 读取。
- 已授权的本机网页使用 `GET /api/v1/programs/examples` 获取示例。`POST /api/v1/programs/validate`、`POST /api/v1/programs/freeze` 和 `POST /api/v1/programs/plan` 直接接收程序。`POST /api/v1/programs/run` 接收 `program` 对象和可选的 `sync` 布尔值。`GET /api/v1/programs/local` 列出主动留在本机的记录，`GET /api/v1/programs/local/{record_id}` 读取其中一份完整结果。
- 网页用 `POST /api/v1/programs/source` 解析 `{"result": ...,"group": ...}`，取得事件日和代码。选逐日名单时用 `from_day` 和可选的 `from_change` 替换 `group`。用 `POST /api/v1/programs/follow` 传 `request` 和可选的 `sync`。Python 入口为 `kan.api.FollowRequest` 与 `kan.api.run_follow`。

同一程序重跑时，行情修订、名单和分类变化都可能改变结果。历史统计只描述给定范围和样本内发生的事实，历史价格不预示未来，不构成投资建议。
