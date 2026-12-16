# AI agent 快速开始

用 `kan ai --format json` 查看本机版本、研究入口和最小示例。将 `example` 对象交给 `kan program - --check` 即可离线校验。查完整命令目录用 `kan ai --commands --format json`，查参数用 `kan <命令> --help`。裸 `kan` 与 `kan 600519` 会启动网页。

使用 [MCP](mcp.md) 时先给 `kan_program` 传 `{}`。将返回的 `example` 原样传回即可校验，改成 `view="plan"` 预检，去掉 `view` 运行。读概览里的覆盖、日期和提示。用 `kan_replay` 加 `run_id` 继续查证据，用户要求留到本机网页时再传 `send_to_web=true`。升级后若工具定义仍不一致，请重连 MCP 并刷新工具列表。

跨年研究可设 `lookback_days` 至 1,260。先看 `--plan` 的日线、复权连续性和约束缺口。用 [chip](research-inputs.md#盘后筹码) 读取下一交易日可见的筹码。要核对持满 N 场后的开盘，在完整费用假设中设 `execution.exit_at="next_open"`。分别报告行情、可判、事件、[路径与模拟](execution.md)的分母。

## 从一份研究程序查到反例

下面的例子使用调用方填写的基础事件，对照收涨和量增加。想检查额外条件的影响，应先保留加条件前的原池。此例需要本机存在相应日期的日线截面。

```bash
kan program --schema --report audit
kan program --example audit --event "close > open" > audit.json
kan program audit.json --check
kan program audit.json --plan
kan program audit.json --report audit --save-run run.json
kan replay run.json --report trace
kan replay run.json --verify
```

先核对 `coverage.events` 和 `analysis.audit.overall` 的保留、剔除、未知。检查后续完整数，再看保留组相对可判断原池改变了多少。需要不同角度时按[报告选择表](programs.md#一次计算按需取证)读取。已保存程序完整结果就用 [replay](replay.md)，无需重复读行情。输入和结果可能含私人名单，请在本机处理。

- 已有趋势筛选定义或结果时用 [`--from-trend audit`](trend-audit.md) 保留筛选前范围。只想沿用命中代码可用 `--from-result`。
- 需要按日验证多个数值变量时，一次传 `analysis.factors.fields`。用 `profiles` 对比少量股票，`segments` 对比交叉分组，`similar` 查询按历史特征选出的案例。可将自带数值以 `inputs` 的 [series](research-inputs.md) 输入。
- 多轮人工或模型选择记录按日期传给 [`kan cohorts`](cohorts.md)，保留同批原池和可重叠的组。多季财报与披露记录用 [`kan dossier`](dossier.md)，留意可见日。

## 让一次提问可以继续修改

涉及先后顺序、行业比较、指数差值或事件后多个窗口时，用[研究程序](programs.md)。示例、校验、执行和复筛可以直接通过标准输入串联。

```bash
kan schema --section program --format json --compact
kan program --example pullback --event "then(breakout, pullback, 5)" > study.json
kan program study.json --check
kan program study.json --counts-only
kan program study.json --summary | kan trend --from-result - --show amount_yi,ma_gap_abs_pct:5:20 --summary
```

`--check` 只解析。运行后先看 `coverage.evaluated` 和各窗口的完整样本数。复筛直接沿用 `matched_codes`，不从截断的历史明细重建名单。反向也可以用 `kan program study.json --from-result previous.json` 研究上次趋势筛选的命中股。这个子集已经按上次条件筛过，研究原条件的发生频率时应保留最初的完整范围。

## 从条件到分组复核

先确认 `kan ai` 已列出 `follow`。程序中用 `analysis.compare` 指定多个布尔步骤，各自独立取样。用 `analysis.breakdown` 将主事件按原行业、月份、日期或数值边界分开统计。不同窗口若要使用相同事件，打开 `analysis.common_windows`。完整定义和可运行片段见[对照与分组](programs.md#对照与分组)。

```bash
kan program study.json --plan
kan program study.json --summary --events-jsonl events.jsonl > result.json
kan follow result.json --windows 1,3,5 --benchmark 000300.SH --summary
```

- 先校验，再预检本机缺口，得到用户授权时用 `--sync` 补齐所需行情。检查运行结果中的实际分母，明细分页不影响汇总。
- 跨批次改变条件时先执行 `kan program study.json --freeze-scope > fixed.json`，再基于固定程序调整公式。MCP 使用 `view="freeze_scope"`。股票、简称和行业按固定时的本机目录，价格每次重新读取。
- 问每天新出现、持续或退出多少时，启用 [`analysis.timeline`](programs.md#逐日变化)。摘要含各日计数。要追踪其中一天，保存完整输出后用 `kan follow full.json --from-day 2026-12-08 --from-change entered`。当天资料不足或范围变动单列，不计作条件退出。
- 只有显式声明的对照步骤或实验组可以用 `--from-group` 指定。复筛用 `kan trend --from-result` 或 `kan program --from-result`，原名单的事后核对用 `kan follow`。不要重新在今天的范围内筛一遍来代替原名单。
- MCP `kan_program` 用 `view="plan"` 预检。MCP `kan_follow` 接收 `event_date` 和 `codes`，不接收本机文件路径。ETF 基准的格式为 `ETF:510300.SH`，须有基金日线和同日复权因子。ETF 用作基准，不加入 A 股股票池。

## 用一个程序组合多种研究条件

按安装版本查询 `kan schema --section program --format json --compact` 的 `research`。模板 `regime`、`disclosure` 和 `intraday` 分别包含[市场与参数](parameter-research.md)、[财务和分钟](research-inputs.md)示例。使用 `historical_scope: {}` 前先检查[历史名册](historical-scope.md)的覆盖和缺口。要在给定假设下核对[成交约束](execution.md)，显式填写 `execution` 和窗口。单个事件的原价、费用与阻断原因见完整结果 `events[].execution`。

```bash
kan program --example regime --event "放量 and 上涨占比 > 50" > grid.json
kan program grid.json --plan
kan program grid.json --counts-only
```

在 MCP 的 `kan_program` 和 Python 的 `ResearchProgram` 中使用同一 JSON。MCP 查看逐组统计用 `view="counts"` 或 `view="full"`。参数实验的主名单、导出事件和分组属于第一组。逐组检查 `sweep.trials`，核对未到期、跨界、验证样本与净变化分母。仅有一段样本时不能据此判断稳定性。

## 从单个指标开始

先执行 `kan schema --section metrics --format json --compact` 或 MCP `kan_schema(section="metrics", compact=true)`。字段的 `window` 为真时填窗口，带 `secondary` 说明的字段还须填写第二参数。省略 `--compact` 可以读取完整定义。以下为语法示例，窗口与阈值均需按本次问题指定。

```bash
kan trend --codes 000001,600519 --show ma_spread_pct:5:20,ma_change_pct:20:5,positive_segments:5:4 --summary
kan trend --codes 000001,600519 --where ma_spread_pct:5:20:gt:0 --show return_ex_top_pct:20:1 --summary
```

同一个指标可用来取值、设条件、对照组间变化及核对历史。例如 `ma_change_pct:20:5` 对应 `{"field":"ma_change_pct","window":20,"secondary":5}`，增加 `"operator":"gt","value":0` 可检验该均线是否较 5 个交易日前上升。上榜和触及涨停的天数支持窗口 1。资料不足时先核对缺口，事件同步可能需要按来源、按交易日多次请求。详见[指标口径](trend-research.md#可组合的日线指标)。

## 接着上次的结果筛

先用 `kan study catalog` 读取指标、单位和是否需要窗口，命令默认输出 JSON。以下是一次历史查询的语法示例，需本机有对应交易日资料。首条命令限定主板和创业板，限制总市值，附带当日换手率与五日合计换手率。第二条只在首条的命中名单中检查新一天的条件。

```bash
kan trend --universe all --board main,chinext --as-of 2026-11-03 \
  --up-days 2 --where market_cap_yi:gt:50 \
  --show turnover_rate,turnover_sum_pct:5 --summary > first.json

kan trend --from-result first.json --as-of 2026-11-04 \
  --joint-up-days 1 --where turnover_rate:lte:3 --summary
```

- 大范围先用 `--counts-only`。需要复筛或查看每只的实际值，用 `--summary`。需要图证、原始范围及逐股缺口，用 `--format json`。计数模式优先级最高，不返回代码，无法充当复筛文件。
- 结果文件可来自网页「下载结果」或 CLI。管道可用 `--from-result -`。只继承命中代码，无命中会停止。命令行未给日期时使用最近收盘，网页导入会预填原收盘日并等待确认。同一日追加限制也要明确传原日期。需要放宽旧条件或找当时被排除的股票时，请回到原始范围。
- 多行业可用 `--industry 电子,通信` 或重复传入 `--industry`。遇到行业错误先核对名称和分隔符，保留用户限定的范围。
- JSON 或 MCP 传 `industries: ["电子", "通信"]`。零命中时先查 `coverage.evaluated` 和 `condition_coverage`。条件缺值按筛选前范围统计，`all_missing` 表示这一项没有可用值。
- 「加一列」用 `--show`。查看 [`column_coverage`](trend-research.md#板块与复筛) 区分无命中、整列缺失和部分缺失。`zero` 只计实际零值，`column_missing` 只计命中行的空值，筛选条件的缺口另见 `coverage.missing`。连续段累计涨跌幅见 `rows[].current_segment.return_pct`，同时核对方向、起始基日和 `bound`。
- MCP `kan_trend` 对应 `boards: ["main","chinext"]`、`columns: [{"field":"turnover_rate"},{"field":"turnover_sum_pct","window":5}]`、`counts_only: true` 或 `summary: true`。复筛把上次 `matched_codes` 原样放入 `codes`。勿把空名单替换为全市场。
- 没有对应日期的行情时按用户要求显式加 `--sync`（MCP 用 `sync: true`）。`trend` 与 `experiment` 均支持。仅查询时不补行情。对照两套定义时应保留原始范围。

## 多组条件对照

例如用户问“20 日上涨的股票，去掉最高两天的影响后，还有哪些符合？与前一天相比呢？”把同一范围、日期和两种定义一起传入。下方数值仅演示这个问题，可保存为 `request.json`。

```json
{
  "universe": "codes",
  "codes": ["000001", "600519", "000858"],
  "as_of": "2026-12-08",
  "compare_to": "previous_session",
  "variants": [
    {"name": "区间上涨", "conditions": [
      {"field": "return_pct", "window": 20, "operator": "gt", "value": 0}
    ]},
    {"name": "去掉两天后仍上涨", "conditions": [
      {"field": "return_pct", "window": 20, "operator": "gt", "value": 0},
      {"field": "return_ex_top2_pct", "window": 20, "operator": "gt", "value": 0}
    ]}
  ]
}
```

```bash
kan experiment --schema
kan experiment request.json --counts-only
kan experiment request.json --summary
kan experiment request.json
kan experiment request.json --open
```

按需选一步即可。文件名换成 `-` 可读标准输入。默认 JSON。大范围先用 `--counts-only` 只取分组、交并集计数与覆盖。需要各组完整命中代码用 `--summary`，返回长度随名单增长。两者同传取计数版。要解释分歧或差一项，读取完整输出，关注 `rows[].outcomes[].current.conditions` 和 `previous`。计数模式只精简输出，不减少计算范围。

`--open` 只启动本机网页并预填条件，确认后才运行。已有页面时，在“趋势筛选 → 对照条件”直接导入 JSON。网页可以复制问题和条件，或下载固定全池代码和日期的复查文件。文件可能包含个人代码，仅按用户授权分享。MCP `kan_experiment` 直接接收上面的字段，另可传 `counts_only: true` 或 `summary: true`。详见[比较口径](trend-research.md#条件对照与复查)。

查看已有日线不会自动下载缺日、上市名单或行业归属。完整市场缺少名单时，明确更新市场数据（例如准备两个 20 日窗口，按需执行 `kan fetch --missing-sessions 41`）。首次或过期交易日历仍可能联网。对历史查询请保留用户要求的实际日期。

## 单项研究与观察

`kan discover` 的行业和成员字段 `relative_return_pp` 以原查询范围有效股票的窗口涨跌中位数为基准，单位为百分点。保存图中选取的行业时，提交原 `query`（将 `as_of` 固定为已查看日期）、顶层 `industry` 和所选行业的 `expected_fingerprint`。缩小查询范围会同时改变基准。

> 用 `uv tool install manmankan` 安装，用 `kan --version` 和 `kan ai` 发现实际能力。

当前主线是观察群体现象、核对成员证据，再明确条件研究。先用 `kan discover --format json` 或 MCP `kan_discover` 获取完整范围的分布、行业剖面和同组变化；保留日期、窗口和各自分母。用户明确要求保留时，用 `kan observe` / MCP `kan_observe` 保存当时的事实与用户文字，之后显式复看同一批成员，不自动生成候选或判断。

明确条件仍用 `kan trend` / `kan_trend`，历史事件用 `kan study`。波段参数、连续段、位置、两日比较与形态检索的精确口径见[研究契约](trend-research.md)，模型不另算金融指标，也不把未知当未命中。

`manmankan` 给外部 AI agent 提供可审计的 A 股数据输入：共享趋势与历史研究契约、CLI、JSON、字段白名单和本地 MCP。工具不内置 LLM；AI 整理用户明确的问题与参数，由确定性 Python 服务计算事实与证据。

`kan research` 可直接取得个股研究事实。默认包含行情、估值、财务，也可只查需要的维度：

```bash
kan research 600519 --dimensions fundamentals --refresh --format json
kan research 600519 --dimensions income,balancesheet,cashflow --format json
```

这些命令只取请求的财务材料，不要求先拉 K 线。三表额外返回实际公告日、报表类型及累计/期末口径，跨表比较先核对报告期，不能把累计值当成单季值。CLI、Python 和 MCP 共用 [`research.md`](research.md) 的请求与证据契约。

## 核对已经形成的价格趋势

先明确窗口和研究的现象。三个相邻窗口的收盘变化可直接用 `kan trend --universe all --where min_segment_return_pct:20:gt:0 --format json` 核对（例中每段 20 日）。核对已有日线用默认查询，要补缺再查时加 `--sync`，MCP 对应 `kan_trend(conditions=[...], sync=true)`。同一请求可核对不同窗口的均线偏离、最大收盘回撤、去掉涨幅最大两日后的复合涨跌。逐段收益与起止日期随结果返回，不需要再导出行情编写脚本。

读取 `coverage.total/evaluated/matched/missing/excluded_st`，保留实际截止日和缺口。只在明确要求时按当前名称排除风险警示股。参数、窗口与复权口径见[趋势研究](trend-research.md#多个区间的价格走势)。

## 先观察市场变化

无需先假定股票条件：`kan discover --window 20 --format json` 返回完整范围的当前分布、行业剖面、相邻等长窗口比较、固定成员轨迹和逐股成员。MCP `kan_discover` 接收同一个 `DiscoveryQuery`，HTTP 为 `POST /api/v1/discovery`。

解释时保留 `as_of`、`window` 和各自分母。`market.current.available`、`market.comparison.available`、`market.history_available` 可能不同，不可混用。下钻收益桶用成员 `distribution_bin`，下钻变化用 `transition`，不在客户端重算分组。

观察属于描述性统计，默认20日窗口不是选股条件；需要选股时，用户明确规则后才调用 `kan_trend`。不把上涨占比、迁移或历史中位数写成未来概率、评级或推荐。

## 1. 安装和发现

日线条件同时涉及阳线、相对前收上涨、区间低点日期时，先运行 `kan ohlc --help`，
再传入用户已明确的全部参数。该入口固定复权基准并返回逐日证据，详见
[`ohlc-screen.md`](ohlc-screen.md)；不能把 `trend --up-days`、`trend --bull-days` 或 `find --up-days`
中的某一个口径当成两者交集；仅要求连续两者同时满足时可明确使用 `kan trend --joint-up-days N`。

```bash
uv tool install manmankan
kan --version
KAN_NO_UPDATE_CHECK=1 kan guide
KAN_NO_UPDATE_CHECK=1 kan study catalog
KAN_NO_UPDATE_CHECK=1 kan find --codes 600519,000858 --format json --dry-run
```

源码 main 或支持示例清单的版本，可以继续发现更多命令：

```bash
kan schema --format json --section commands --compact
kan schema --format json --section find --compact
kan guide
kan daily --format json
kan examples --format json
kan fields list --format json
```

`kan schema --format json` 是给 agent 的统一发现入口；`--section` 可只取 `commands` / `find` / `mcp` / `errors`，`--compact` 用于降低上下文。

`kan examples --format json` 会返回机器可读的候选命令清单。实际输出会包含更多示例，AI agent 可以先读 `examples[].command` 再选择最短命令：

```json
{
  "command": "examples",
  "examples": [
    {
      "title": "首次结构 smoke",
      "command": "kan find --codes 600519,000858 --format json --dry-run",
      "detail": "只返回查询计划；确认 CLI、JSON envelope、退出码和免责声明正常。"
    },
    {
      "title": "代码池字段补全",
      "command": "kan find --codes 600519,000858 --fields @core,@valuation,@moneyflow,@technical --format json",
      "detail": "显式代码池无 filter 也会按字段补客观数据，不需要伪造永真 filter。"
    },
    {
      "title": "真实行情坐标 JSON",
      "command": "kan scan --codes 600519,000858 --periods 5,20,60,180 --format json",
      "detail": "拉公开日 K；输出多周期位置、区间涨跌、共振和数据截止日。"
    }
  ]
}
```

这些命令只是入口示例；运行结果仍然要按 `ok` / 退出码 / `data_availability` / `disclaimer` 规则处理。

如果在仓库源码里调试，用：

```bash
uv sync
KAN_NO_UPDATE_CHECK=1 uv run kan examples
KAN_NO_UPDATE_CHECK=1 uv run kan schema --format json --section find --compact
KAN_NO_UPDATE_CHECK=1 uv run kan examples --format json
KAN_NO_UPDATE_CHECK=1 uv run kan fields list --format json
```

源码调试时也可以用 `uv run kan schema --format json --section find --compact`、`uv run kan examples --format json` 和 `uv run kan fields list --format json` 确认机器可读 schema、examples 与字段 / preset 清单；这些 discovery smoke 都不拉行情。需要验证某个 `find` 调用路径但不取数时，用 `--dry-run`。

Windows / PowerShell 源码调试时，环境变量要先写进 `$env:`：

```powershell
uv sync
$env:KAN_NO_UPDATE_CHECK = "1"
$env:PYTHONUTF8 = "1"
uv run kan schema --format json --section find --compact
uv run kan examples --format json
uv run kan fields list --format json
```

这些 discovery smoke 用于确认机器可读 schema、examples 与字段 / preset 清单，不拉行情；需要验证某个 `find` 调用路径但不取数时，用 `--dry-run`。`$env:PYTHONUTF8 = "1"` 用于降低中文和 `≠`、`·` 等符号在部分 Windows 终端里的编码风险。

## 2. 常用首用路径

### 趋势条件与历史证据

当前条件用 `kan trend` 或 MCP `kan_trend`。保存条件不会触发行情查询或历史计算；
需要核对过去时，明确范围、窗口和条件，再执行 `kan study run query.json --format json`。
`kan study list/show/rerun` 管理历史研究，逐事件图证读取当次封存行情。

```bash
kan study catalog
kan study schema
kan trend --universe personal --down-days 3 --format json
kan study list --format json
```

不得把模糊描述静默换成阈值，把 `null` 改成 `0`，或拿当前匹配股票替代原完整研究范围。

### 查询计划 smoke：不取数

用于确认安装、入口、JSON envelope、免责声明、退出码和查询路径都正常。这个命令只返回计划，不触发行情拉取。

```bash
kan find --codes 600519,000858 --format json --dry-run
```

AI 处理规则：

- 先检查 `ok` 或命令退出码。
- `mode=query_plan` 表示还没有形成行情事实。
- 读取 `data_plan.data_sources`、`data_plan.high_cost_dimensions` 和 `output.included_dimensions`，再决定是否真实取数。
- `disclaimer` 必须保留到下游输出。

### 代码池字段补全：无 filter 也取宽表

用于 agent 已有一批代码后，直接补估值、资金、技术等客观字段，不需要伪造永真 filter：

```bash
kan find --codes 600519,000858 \
  --fields @core,@valuation,@moneyflow,@technical \
  --format json
```

AI 处理规则：

- 先读 `data_availability`，区分已请求、缺数据和未请求。
- `triggered_filters` 为空是正常状态，表示这次是字段补全，不是条件筛选。
- 不要把某个字段值解释成买卖信号。

### 真实行情坐标：会拉公开日 K

用于拿到多周期位置、区间涨跌、共振和数据截止日。首次运行会建立本地缓存，可能需要几十秒；后续同日运行会快很多。

```bash
kan scan --codes 600519,000858 --periods 5,20,60,180 --format json
```

AI 处理规则：

- 读取 `data_cutoff` / `fetched_at`，不要假设数据是实时的。
- `position_pct` 是区间坐标：`0` 接近该周期最低，`100` 接近该周期最高。
- `low_resonance` / `high_resonance` 是多个周期同时触及阈值的计数，不是行动信号。
- `null` 表示该维度没有可用数据；不要把它当作 `0`。

### 日内范围与明确阈值复核

用于查看单只股票过去完整交易日的日内下探、上冲范围，以及触及某一幅度后的收盘事实：

```bash
kan range 600519 --format json
kan range 600519 --down 3 --up 7 --format json
kan range --codes 600519,000858 --format json
```

AI 处理规则：

- 每日涨跌都以前一交易日收盘为基准，只使用完整日 K。
- 默认比较 `--periods 5,15` 两个短窗口，并展示 `--levels 75,85,90,95` 四档线性插值分位；读取结果时同时保留实际覆盖率与样本数。
- 人读终端按方向分组、同档各周期相邻；单股和批量都保留全部请求档位与条件结果。解释比例时必须同时给分子/分母：`1/1` 不能只改写为 `100%`，零触及不是零概率。
- `--down 3 --up 7` 只复核用户明确给出的 `-3%` 下探与 `+7%` 上冲，不代表工具替用户选择阈值。
- 指定幅度在终端优先用文字回答，然后才展示档位表；`close_positive` 是相对前收上涨，不是持仓盈利。短窗口包含在长窗口内，不能把两窗口视作独立验证。
- `--down/--up` 接受非负值；显式 `0` 会复核零幅度线，省略参数才表示不请求该方向的自定义阈值。
- 单股参数与 `--codes` 二选一；`--codes` 只接受最多 20 个不重复的 6 位代码，并保持输入顺序。
- 批量 JSON 读取 `studies`、`errors` 与 `partial`；只要 `errors` 非空，顶层同时存在统一 `error`。`partial=true` 时成功股票仍在 `studies`，命令同时以非零码退出。单股 JSON 仍读取 `study`。
- 每条上下行阈值的 `reference_price` 是用该股票当前参考收盘折算后，按 0.01 元价格档 `ROUND_HALF_UP` 得到的两位价格；不要把它当作历史事件日价格。
- `threshold_pct` 是统计实际采用的 4 位小数公开阈值，可原样传给 `--down/--up` 得到相同触及与覆盖证据；不要用未公开的隐藏小数重算分类。
- 只能把结果解释为历史日内范围和触及后收盘事实；不得改写成止损/止盈推荐、最佳参数或未来涨跌概率。

## 3. 可复制提示词

把 `kan find --codes ... --format json` 或 `kan scan --codes ... --format json` 的输出粘给外部 AI 时，可以直接用下面的提示词。提示词只让 AI 解释和整理数据，不让 AI 给交易结论。

### 解释 JSON 字段和缺数据状态

```text
你是 A 股数据解释助手。下面是 `kan find --codes 600519,000858 --fields @core,@valuation,@moneyflow,@technical --format json` 的输出。

请先检查 `ok`、`error`、`data_availability` 和 `disclaimer`，再用中文说明：
1. 每个顶层字段的含义。
2. `triggered_filters` 为空时说明这是字段补全，不是筛选命中。
3. 哪些维度已形成证据，哪些维度未请求、不可用或缺失。

不要输出买卖建议、持仓建议、目标价、涨跌预测或股票评级。最后原样保留免责声明。

JSON:
```

### 转成后续核验清单

```text
你是研究助理。下面是 manmankan 的 JSON 输出，请把它整理成后续核验清单，不要给交易结论。

要求：
- 只使用 JSON 中已经存在的字段，缺失字段标为“未形成证据”。
- 每只股票最多列 3 个已知事实和 3 个待核验问题。
- 如果 `data_availability` 显示某维度不可用，不要补推断。
- 原样保留 `disclaimer`。
- 不输出买卖建议、持仓建议、目标价、涨跌预测或“强/弱/好/坏”评级。

JSON:
```

## 4. 低上下文 JSON

`kan find` 支持紧凑 JSON 和字段白名单：

```bash
kan find --industry 半导体 --format json --fields @core,@context
kan find --codes 600519,688981 --format json --fields @core,@retail
kan find --codes 600519,688981 --format json --agent-summary
kan find --all --pe lt:20 --format json --compact --no-compact-context
kan scan --all --periods 20,60,180 --format json
kan range 600519 --periods 5,15 --levels 75,85,90,95 --format json
kan range --codes 600519,000858 --format json
kan trend --universe all --down-days 3 --format json
kan board trend --kind industry --up 3 --format json
kan board trend --kind theme --up 3 --candle --format json
kan find --codes 600519,000858 --roe gt:10 --fields @core,@fundamentals --format json
```

`kan board trend` 把板块指数作为 OHLC 序列计算：默认比较“今日收盘与前日收盘”，`--candle` 改为比较“当日收盘与当日开盘”。因此“连续上涨 3 天”和“连续 3 根阳线”是两个不同口径；读取 JSON 的 `mode` 后再解释 `streak`。

板块指数研究的 Python 入口是 `kan.api.query_board_trends`、`query_board_pulse` 和 `create_board_review`。这些入口只描述指数连续事实、成员涨跌分布与跨日变化，没有对应的旧板块 HTTP 路由或每日复看 Web 页。成员涨跌不能改写成指数权重贡献或新闻因果。

字段和 preset 以命令输出为准：

```bash
kan schema --format json --section find --compact
kan fields list --format json
```

`--all`、估值、资金、技术、筹码、股东等维度可能依赖 TuShare token 或上游接口权限。用 `data_availability` 区分未请求、不可用和缺失。

`--all` 可作为完整上市 A 股（含北交所 / ST）股票池 selector 用在 `find`、`scan`、`low`、`high`、`fetch`。`find --all` 走截面数据；`scan/low/high/fetch --all` 走全市场 K 线池。`kan fetch --all` 按交易日批量并发拉取并拆分逐股缓存，默认 360 个交易日；`--workers/-j 1..32` 可设硬上限，其中全市场大响应网络链路最多使用 12 路。若批量源不可用，命令会快速失败而不会静默退化成数千次串行请求。若上游全市场响应明显不完整，会返回 `tushare_data_contract_error` 且不缓存该响应；这表示当前配置的 TuShare endpoint 偏离官方接口语义，不是筛选结果为空。

`@fundamentals` 包含 ROE、净利润同比、营收同比，以及报告期 `end_date`、公告日 `ann_date` 和来源检查时间 `fetched_at`；缓存最多复用24小时。全市场模式不支持这类逐股高成本维度，先用 `--codes`、`--industry` 或 `--theme` 缩小候选池。

`--agent-summary` 只返回字段覆盖、缺数、分布和少量样本，适合大池首轮读取；明细再用 `--limit/--offset` 分页取。

需要跨同一 agent 会话减少重复输出时，可以显式使用本地快照：

```bash
kan find --codes 600519,000858 --fields @core,@valuation --format json --snapshot
kan find --codes 600519,000858 --fields @core,@valuation --format json --since <snapshot_id>
```

`snapshot_delta` 只比较结构化字段值的 added / removed / changed，不解释变化含义。

## 5. MCP 接入

预览可写入的本机客户端配置：

```bash
kan mcp install --dry-run --format json
```

`--dry-run` 只预览，不写配置；`--format json` 会返回 `results[].client/status/target/detail` 和 `summary.status_counts`，适合 agent 决定是否继续写入。脱敏输出样例见 [`docs/mcp.md`](mcp.md)。

只注册指定客户端：

```bash
kan mcp install --client <client>
```

直接启动 stdio server：

```bash
kan mcp serve
```

启动本机 Streamable HTTP endpoint：

```bash
kan mcp http --host localhost --port 8765 --path /mcp
```

HTTP transport 默认只绑定本机地址，并检查浏览器 `Origin`。它适合本机 agent、浏览器插件或调试工具连接；不要把本机 MCP 端口直接暴露成公网服务。

MCP 提供 CLI/JSON 工具，以及直接调用共享服务的 `kan_trend` 和 `kan_research`。`tools/list` 会暴露 `inputSchema` 和 `outputSchema`；`tools/call` 保留 text content，并返回可校验的 `structuredContent`。AI 调 MCP 时要检查 `isError` / `ok:false`，读取 coverage、warnings 和 evidence，把数据解释为研究输入而不是交易结论。

支持的客户端和写入规则见 [`docs/mcp.md`](mcp.md)。

## 6. 错误处理

JSON 模式下业务错误使用 envelope：

```json
{
  "ok": false,
  "error": {
    "code": "data_unavailable",
    "message": "...",
    "hint": "例: ..."
  }
}
```

处理顺序：

1. 检查进程退出码或 MCP `isError`。
2. 如果 JSON 有 `ok:false`，只读 `error.code/message/hint`，不要解析 `results`。
3. 如果 `data_availability` 标记维度缺失，明确说明该维度未形成证据。
4. 不要基于空字段补全推断。

需要把 JSON envelope 或错误输出贴到 GitHub 时，先看 [`SUPPORT.md`](../SUPPORT.md) 区分 Issues / Discussions；公开反馈前按 [`安全反馈说明`](china-quickstart.md#8-反馈问题时请带上这些信息) 脱敏 token、代理账号、本机路径和真实持仓金额。

## 7. 合规输出边界

可以说：

- "600519 在 180 日区间的位置百分位为 X。"
- "该命令返回了符合用户显式规则的候选池。"
- "资金 / 估值维度本次不可用，不能据此比较。"

不要说：

- "应买入 / 应卖出 / 适合持有。"
- "目标价是 X。"
- "这是优质标的 / 强信号 / 策略结论。"

完整边界见 `docs/compliance.md`。
