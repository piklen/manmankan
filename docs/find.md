# kan find 数据契约

AI 的研究入口见[快速开始](ai-quickstart.md)。已有筛选需要保留筛选前范围时，用 [趋势筛选转程序](trend-audit.md)。输入和输出的分支见[报告选择](programs.md#一次计算按需取证)。`kan replay` 只接收程序完整结果，多批原池与独立分组用 [cohorts](cohorts.md)。

带先后顺序、相对比较和后续统计的条件见[研究程序](programs.md)。趋势、实验或程序结果可交给 [`kan follow`](programs.md#追踪原名单) 核对原名单，`find` 的查询计划不含这类命中证据。

研究程序传入 `analysis.timeline: true` 后，输出的 `analysis.timeline[]` 按日返回覆盖、命中、采样与变化计数。仅完整输出带 `codes` 分组名单，字段和选取规则见[逐日变化](programs.md#逐日变化)。

跨窗口的价格条件查询走 [趋势筛选契约](trend-research.md#多个区间的价格走势)。`kan trend --where` 对应 `StudyCondition`；两类筛选的字段、覆盖和返回结构各自定义。

需要严格同时满足阳线、收盘上涨和区间低点日期时，使用
[`kan ohlc`](ohlc-screen.md)。该独立入口固定复权分母、显式接收全部阈值，
JSON 保留完整匹配、覆盖率和逐日原始证据。

`kan find` 是用户主导的条件筛选器。规则必须由命令参数显式给出;工具只返回符合规则的数据,不提供评分、评级、目标价、买卖建议或策略 preset。

研究程序的 `coverage.historical_quoted`、路径与成交分别计数，详见[结果分母](programs.md#读懂结果)。[筹码输入](research-inputs.md#盘后筹码)使用 `chip_observations` 核对时间和完整性。[单股证据](research.md#稀疏事件)的 `event_status` 区分未见事件与资料缺失。市场观察 `current.negative_share` 按有效复权收盘分母统计。

## 命令与查询边界

`kan ai --format json` 返回 `command`、`package_version`、`start`、`example`、`analysis`、`tasks` 和 `next`。`example` 可直接传给 `kan program - --check`。研究程序校验失败时，`error.code` 为 `invalid_program`，按 `error.field` 定位首个问题，结合 `error.message` 和 `error.hint` 修改。

`kan ai --commands --format json` 返回 `command`、`package_version` 和 `commands[]`。每项包含命令路径 `name`、用途 `description`、是否接受 `--format json` 的 `json_option`。默认输出 JSON 的命令也可能没有该参数。结构说明见 `kan schema --section commands --format json`。

`find` 提供位置、财务等条件的即时查询。Web 趋势筛选使用 `TrendSearchQuery`。多组日线条件用 [`kan experiment`](trend-research.md#条件对照与复查)，默认输出逐股结果，支持 `--summary` 和 `--counts-only`。三者分别按自己的请求契约运行。

## JSON 输出

```bash
kan find --industry 半导体 --pos 180:lt:10 --format json
kan find --industry 半导体 --pos 180:lt:10 --format json --compact
kan find --all --pe lt:20 --format json --compact
kan find --all --pe lt:20 --format json --compact --no-compact-context
kan find --industry 半导体 --format json --fields @core,@valuation
kan find --codes 600519,688981 --format json --fields @core,@retail
kan find --codes 600519,688981 --format json --fields @core,@valuation,@moneyflow,@technical
kan find --codes 600519,688981 --format json --dry-run
kan find --industry 半导体 --format json --agent-summary
```

两种 JSON 共享顶层字段:

| 字段 | 含义 |
|---|---|
| `ok` | 成功时为 `true`;业务错误 envelope 中为 `false` |
| `schema_version` | `kan find` JSON 契约版本,与包版本不同 |
| `command` | 固定为 `find` |
| `mode` | 仅 `--all` 路径为 `cross_section` |
| `result_schema` | `full`、`compact`、`fields`、`agent_summary` 或 `delta` |
| `rule` | 候选池和用户输入的 filter |
| `results` | 返回结果,已按 `--limit` 截断；`agent_summary` 模式只保留少量样本 |
| `data_availability` | 本次候选池维度可用性统计 |
| `stats` | 候选池、命中数、展示数、数据截止日、stale |
| `disclaimer` | `kan find` 强制免责声明 |

### full vs compact

`--format json` 默认是 `result_schema=full`:每只股票尽量保留完整位置上下文和已取到的维度对象,适合落盘审计或下游程序精细处理。

`--format json --compact` 是 `result_schema=compact`:每只股票只保留首轮筛选常用字段:

- `code` / `name` / `price`
- `lot_cost` / `cash_usage_pct` / `market_board` / `permission_note` / `volume_price_state`
- `triggered_filters`
- `positions` / `low_resonance` / `high_resonance`
- 若本次规则请求了对应维度,保留该维度摘要,例如 `valuation.pe_ttm`、`moneyflow.net_amount`、`technical.rsi_6`
- `data_time`;若 ST、涨停、跌停为真,才出现 `is_st` / `limit_up` / `limit_down`

compact 不等于改变筛选规则,只改变 JSON 字段量。需要完整字段时去掉 `--compact`。

默认 compact 会包含 `positions` / `low_resonance` / `high_resonance`;在 `--all` 下这需要全市场 K 线快照。若首轮只需要截面指标,可加 `--no-compact-context`:

```bash
kan find --all --pe lt:20 --format json --compact --no-compact-context
```

该开关只影响 compact 输出里的位置/共振/涨幅/连阳上下文;若命令本身带 `--pos`、`--resonance`、`--gain`、`--up-days` 等 K 线 filter,仍会取快照用于筛选。

### fields

`--format json --fields LIST` 是 `result_schema=fields`:只输出白名单里显式请求的字段,适合把结果继续交给外部程序或模型时控制上下文成本。

`--codes` 显式代码池即使没有 filter，也会走同一套字段补全路径。也就是说，下面的命令会直接补 `@valuation`、`@moneyflow`、`@technical` 等客观字段，不需要加一个永远为真的 filter：

```bash
kan find --codes 600519,000858 --format json \
  --fields @core,@valuation,@moneyflow,@technical
```

字段语法:

- `LIST` 支持逗号或空白分隔,可多次传入,会去重并保持首次出现顺序
- 只接受白名单字段或 registry preset,不做动态嵌套路径解析
- 可用字段示例:`code`、`name`、`price`、`lot_cost`、`market_board`、`permission_note`、`volume_price_state`、`data_time`、`triggered_filters`、`context.positions`、`context.low_resonance`、`valuation.pe_ttm`、`moneyflow.net_amount`、`technical.rsi_6`
- `--fields` 不能和 `--compact` 同时使用;二者都定义结果字段形态
- `--all` 不支持逐股高成本维度字段,例如 `fundamentals.*`、`shareholder.*`

字段 preset 是客观维度包,只负责展开字段列表,不改变筛选、排序或解释:

| preset | 展开内容 |
|---|---|
| `@core` | `code` / `name` / `price` / `data_time` / `triggered_filters` |
| `@retail` | `lot_cost` / `cash_usage_pct` / `market_board` / `permission_note` / `volume_price_state` |
| `@context` | `context.positions` / `context.low_resonance` / `context.high_resonance` |
| `@valuation` | `valuation.*` 常用估值、量价、市值字段 |
| `@valuation_context` | 行业、行业样本、PE/PB 行业内分位和中位 |
| `@fundamentals` | ROE、净利润同比、营收同比、报告期 `end_date`、公告日 `ann_date`、来源检查时间 `fetched_at`；`--all` 不支持 |
| `@moneyflow` | 主力净额和大单/超大单字段 |
| `@technical` | RSI、MACD、KDJ、均线、ATR%、乖离率字段 |
| `@sentiment` | 连板/开板/涨跌停事件字段 |
| `@chip` | 获利盘和成本分布字段 |
| `@shareholder` | 股东户数、前十大流通集中度、北向持股字段;`--all` 不支持 |
| `@relative_strength` | 个股与大盘/所属申万一级行业的区间涨幅差、原始涨幅、行业、对照指数字段 |

示例:

```bash
kan find --industry 半导体 --format json \
  --fields @core,@context,valuation.pe_ttm,moneyflow.net_amount
```

未知字段或未知 preset 会返回 `invalid_fields`。`--fields` 请求某个维度时,该维度会计入 `data_availability`;未请求的维度仍是 `not_requested`。在 `--all` 下,`--fields` 也会反向驱动截面取数,未请求的 moneyflow / technical / sentiment / chip 不会主动拉取。

### query plan / dry-run

`--dry-run` 和 `--explain` 返回 `mode=query_plan`，只验证参数、候选池和字段计划，不取行情或高成本维度：

```bash
kan find --codes 600519,000858 --fields @core,@valuation --format json --dry-run
```

典型字段：

- `rule.pools` / `rule.filters`：候选池和用户显式 filter。
- `output.fields` / `output.included_dimensions`：本次会尝试输出或取数的字段维度。
- `data_plan.data_sources`：预计涉及的本地缓存或 TuShare 数据源。
- `data_plan.high_cost_dimensions`：逐股高成本维度，例如 fundamentals / shareholder。
- `data_plan.unsupported_dimensions`：当前模式不支持的维度。

查询计划只描述数据路径和成本，不承诺耗时、命中质量或数据完整性。

### agent-summary

`--agent-summary` 返回 `result_schema=agent_summary`，适合大池首轮读取：

```bash
kan find --all --pe lt:20 --format json --agent-summary
```

输出会保留：

- `stats` 和 `data_availability`。
- `agent_summary.field_coverage`：字段非空覆盖情况。
- `agent_summary.distributions`：部分数值字段的 min / median / max。
- 少量 `results` 样本。

摘要只描述事实分布和缺数，不输出强弱判断、评分、排序结论或买卖动作。

### snapshot / delta

`--snapshot` 显式写入本地 agent 快照，并返回 `snapshot.id`。普通查询不会自动写状态。

```bash
kan find --codes 600519,000858 --fields @core,@valuation --format json --snapshot
kan find --codes 600519,000858 --fields @core,@valuation --format json --since <snapshot_id>
```

`--since` 返回 `snapshot_delta`，按 `code` 比较结构化结果行的 `added`、`removed`、`changed`。delta 只比较字段值变化，不解释变化含义。

### match mode

多个 filter 默认是 AND 语义,即所有条件都需命中。显式加 `--any` 时改为任一 filter 命中即返回,`triggered_filters` 仍只记录实际命中的条件:

```bash
kan find --any --pos 20:lt:10 --moneyflow-daily gt:10000 --format json
```

### sort / pagination

`kan find` 支持在筛选后排序和分页:

```bash
kan find --all --moneyflow-daily gt:0 --sort moneyflow:desc --limit 20 --offset 20 --format json
kan find --industry 半导体 --pos 20:lt:30 --sort pos_20:asc --limit 30 --format json
```

`--sort` 只接受登记字段,方向为 `asc` / `desc`;未知字段在 JSON 模式返回 `invalid_sort` envelope。`--offset` 先跳过前 N 条,再按 `--limit` 截断;`stats.matched_total` 保留截断前命中数。

### data_availability

`data_availability` 统计的是候选池维度可用性,用于区分“数据缺失”和“事实为 0”:

```json
{
  "basis": "candidate_pool",
  "pool_size": 87,
  "valuation": {"status": "included", "available": 80, "missing": 7},
  "fundamentals": {"status": "not_requested", "available": null, "missing": null}
}
```

`status` 语义:

| status | 含义 |
|---|---|
| `included` | 本次命令尝试取该维度,`available/missing` 为候选池计数 |
| `not_requested` | 本次命令未取该维度;不要把它解读为缺数据 |
| `not_supported` | 当前模式不支持该维度,例如 `--all` 不支持逐股财务和股东结构 |

注意:`sentiment` 是稀疏事件数据;未出现在涨跌停事件表不等于数据源故障。

## filter 数据来源

| filter | 数据源 | 需要 token | `--all` | 频率 | 缺数据语义 |
|---|---|---:|---:|---|---|
| `--pos` | 小池走本地日 K 缓存;`--all` 走全市场 K 线快照 | 小池否;`--all` 是 | 是 | 日频 | 周期不足为不命中;全市场快照不可用时返回 `data_unavailable` |
| `--resonance` | 小池走本地日 K 缓存;`--all` 走全市场 K 线快照 | 小池否;`--all` 是 | 是 | 日频 | 由位置结果计算;周期不足不计入共振 |
| `--gain` | 小池走本地日 K 缓存;`--all` 走全市场 K 线快照 | 小池否;`--all` 是 | 是 | 日频 | 周期不足或缺少前值为不命中 |
| `--up-days` | 小池走本地日 K 缓存;`--all` 走全市场 K 线快照 | 小池否;`--all` 是 | 是 | 日频 | 非连续阳线可为 `0`,不是缺数据 |
| `--rs-index` | 个股本地/快照 K 线 + 大盘指数 index_daily 对照 | 是 | 是 | 日频 | 个股或大盘指数周期不足 / 指数对照缺失为不命中 |
| `--rs-board` | 个股本地/快照 K 线 + 申万一级行业指数对照 | 是 | 是 | 日频 | 个股或行业指数周期不足 / 个股行业未知为不命中 |
| `--pe` | TuShare `daily_basic` 衍生截面指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--pb` | TuShare `daily_basic` 衍生截面指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--dv` | TuShare `daily_basic` 衍生截面指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--turnover` | TuShare `daily_basic` 衍生截面指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--market-cap` | TuShare `daily_basic` 衍生截面指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--volume-ratio` | TuShare `daily_basic` 衍生截面指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--roe` | TuShare `fina_indicator` 最新报告期 | 是 | 否 | 季度/报告期 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--moneyflow` | TuShare `moneyflow` 衍生资金流向 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--moneyflow-daily` | TuShare `moneyflow` 衍生资金流向 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--moneyflow-days` | TuShare `moneyflow` 衍生资金流向 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--rsi` | TuShare `stk_factor_pro` 衍生技术指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--macd-dif` | TuShare `stk_factor_pro` 衍生技术指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--macd` | TuShare `stk_factor_pro` 衍生技术指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--kdj-j` | TuShare `stk_factor_pro` 衍生技术指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--ma-bias` | 小池走本地日 K 缓存;`--all` 走全市场 K 线快照 | 小池否;`--all` 是 | 是 | 日频 | 周期不足为不命中;全市场快照不可用时返回 `data_unavailable` |
| `--atr-pct` | TuShare `stk_factor_pro` 衍生技术指标 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--streak` | TuShare `limit_list_d` 涨跌停事件表 | 是 | 是 | 日频 | 稀疏事件;未出现在事件表通常表示当日未涨跌停 |
| `--winner` | TuShare `cyq_perf` 筹码分布 | 是 | 是 | 日频 | 指标为空为缺数据;整池缺失时返回 `data_unavailable` |
| `--holders` | TuShare `stk_holdernumber` + `top10_floatholders` 衍生 | 是 | 否 | 季度/披露期 | 未披露或未进前十大流通可为 `None`;整池缺失时返回 `data_unavailable` |
| `--top10` | TuShare `stk_holdernumber` + `top10_floatholders` 衍生 | 是 | 否 | 季度/披露期 | 未披露或未进前十大流通可为 `None`;整池缺失时返回 `data_unavailable` |
| `--north` | TuShare `stk_holdernumber` + `top10_floatholders` 衍生 | 是 | 否 | 季度/披露期 | 未披露或未进前十大流通可为 `None`;整池缺失时返回 `data_unavailable` |
| `--exclude-st` | 股票名称 / 候选池元数据 | 否 | 是 | 随候选池 | 静默过滤,不写入 `triggered_filters` |

权限过滤是候选池层面的客观过滤，不写入 `triggered_filters`:`--exclude-star` 排除科创板，`--exclude-bj` 排除北交所；`--all` 暂不支持这两个过滤。

## 候选池

| 池 | 说明 |
|---|---|
| 默认 | 当前 default 自选组 ∪ 真实持仓 |
| `--group` | 指定自选分组 |
| `--only-holdings` | 只查真实持仓 |
| `--only-watchlist` | 只查自选；配合 `--industry` / `--hot` / `--theme` 时取交集 |
| `--industry` | 申万行业成分股 |
| `--theme` | 题材成分股;题材分类来自上游口径 |
| `--hot rank\|surge` | 东方财富热榜 |
| `--codes` | 外部传入代码池,不写入自选 |
| `--all` | 在 `kan find` 中为完整上市 A 股截面池（含北交所 / ST）；同名 selector 也可用于 `scan` / `low` / `high` / `fetch` 的全市场 K 线池；逐股高成本维度不支持 |

## 错误语义

全市场接口若返回的股票数量明显不足，manmankan 会返回
`tushare_data_contract_error`，停止处理且不写入该响应。这个错误表示当前配置的
TuShare endpoint 没有完整实现官方接口语义，不等同于“没有股票符合筛选条件”。

`--format json` 下业务错误返回机器可读 envelope:

```json
{
  "ok": false,
  "command": "find",
  "schema_version": "0.0.6.8",
  "error": {
    "code": "data_unavailable",
    "reason": "data_unavailable",
    "message": "...",
    "hint": "...",
    "next_command": "kan find ..."
  },
  "disclaimer": "..."
}
```

常见 `error.code`:

| code | 含义 |
|---|---|
| `data_unavailable` | 该 filter 依赖的数据源在当前候选池不可用 |
| `tushare_data_contract_error` | 当前配置的 TuShare endpoint 返回明显不完整或语义不一致的全市场响应；该响应不会写入缓存 |
| `empty_intersection` | `--only-watchlist` 后候选池为空 |
| `invalid_fields` | `--fields` 字段未知、为空、与 `--compact` 冲突,或当前模式不支持该维度 |
| `invalid_compact_context` | `--no-compact-context` 未与 `--format json --compact` 一起使用 |
| `invalid_sort` | `--sort` 字段或方向不在登记白名单内 |
| `invalid_codes` | `--codes` 或 `--codes -` 中包含非 6 位 A 股代码 |
| `empty_codes` | `--codes` 解析后没有任何有效代码 |

## 市场趋势与相对强度

`kan discover --format json` 与 HTTP `POST /api/v1/discovery`、MCP `kan_discover` 共用同一结果。`market.current.median_return` 是本期完整成员等权中位涨跌（%）。`members[].relative_return_pp` 为成员本期涨跌减该中位数，`industries[].relative_return_pp` 为行业中位涨跌减同一中位数，均以百分点计。每组的 `benchmark` 返回基准的 `total`、`available` 与 `median_return`；任一侧资料不足时差值为 `null`。行业聚合和成员下钻可在同一范围内对照，范围、窗口与截止日随查询返回。保存行业观察和固定成员复看的接口见[趋势研究](trend-research.md)。

## 日线指标发现

`kan schema --section metrics --format json` 的 `metrics.fields` 按字段返回单位、窗口要求、第二参数与定义。MCP 传 `kan_schema(section="metrics")`。指标值按 `field.window.secondary` 组合键返回，只保留用到的参数。多组对照、单组筛选与历史事件共用[指标定义](trend-research.md#可组合的日线指标)。

## 趋势与波段查询

`kan trend --counts-only` 仅返回覆盖、日期、对照计数、缺口和提示。`--summary` 还返回查询、全部命中代码 `matched_codes`、精简明细及对照变化代码。完整 JSON 与精简结果均可用于 `--from-result`。板块、市值、换手率和仅展示列见[板块与复筛](trend-research.md#板块与复筛)。`kan find` 的原有估值字段沿用其自身单位。

`trend` 的 `--industry` 可重复或用中英文逗号分隔，空项和未知行业返回非零退出码及 JSON `error.message`。精简和计数结果的 `column_coverage` 按命中行报告每个展示列的 `status`、有效数 `available`、缺失数 `missing` 和有效值中的零值数 `zero`。整列缺失时 `warnings` 提示可加 `--sync`。没有命中行时状态为 `no_matches`。

所有 `trend` JSON 结果中的 `condition_coverage` 按 `coverage.total` 统计每个条件指标的可用值、缺失和零值。空范围标记为 `empty_scope`。若 `coverage.matched=0`，先检查 `coverage.evaluated` 和各条件缺口。

`kan trend` / MCP `kan_trend` 使用独立的 `TrendSearchQuery`，全市场范围为 `--universe all`。波段结构、斜率、效率、区间阳阴线以及图证 `swings` 的精确字段与窗口口径见[趋势研究](trend-research.md#波段结构与趋势因子)，运行时契约由 `kan study catalog/schema` 与HTTP OpenAPI提供；不要把这些新字段当成 `find` DSL参数。
