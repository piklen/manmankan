# 慢慢看 · manmankan

**让 AI 把问题写成研究程序，你可以逐条核对条件、反例和历史表现。**

慢慢看是开源、本机运行的 A 股研究引擎。AI 通过 [CLI](docs/ai-quickstart.md)、[MCP](docs/mcp.md) 或 [Python](docs/programs.md) 调用同一套计算。你也可以直接在网页看市场、管理自选、筛选或修改程序。无需绑定模型。

[打开交互历史样本](https://piklen.github.io/manmankan/example.html) · [查看发布说明](https://github.com/piklen/manmankan/releases)

![慢慢看市场观察](docs/assets/readme-market-observation.png)

## 安装与使用

需要 Python 3.11+。

```bash
uv tool install manmankan
kan
```

只记住 `kan` 就够了。它打开本机网页，按 `Ctrl+C` 停止。已知代码可直接运行 `kan 600519`。网页里按 `/` 搜股票，在个股页加入自选。自选与命令行 `kan add`、`kan list`、`kan remove` 共用默认分组。日常用法见 `kan --help`。

已安装可用 `uv tool upgrade manmankan` 更新。首次没有行情可先看历史样本，再到“数据”配置自己的来源并补齐日线。无需注册慢慢看账号。

## 同一批样本，加一条条件会改变什么？

假设先看收盘高于开盘的股票日，再加一条「收盘高于前收」。留下的样本与原池相比，后续涨跌分布变了多少？被剔除的股票里，有哪些后来仍然上涨？可以让 AI 同时交付**程序、完整结果和反例**。

下列专项分析已进入开发主线。先用 `kan replay --help` 确认安装版支持 `--to-web`。需要体验主线可用 `uv tool install --force "git+https://github.com/piklen/manmankan.git@main"`。

```bash
kan program --example audit --event "close > open" > audit.json
kan program audit.json --plan
kan program audit.json --report audit --save-run run.json
kan replay run.json --report trace
```

示例提供收涨和量增加两个附加条件。要单独研究收涨，看「单独加入」或只保留这一条。默认只读本机，先检查所需日期和资料缺口。

**接着问 AI**「把被剔除、3 个交易日后仍收涨的样本找出来，留给我在网页核对。」通过 [MCP](docs/mcp.md) 运行时，AI 可以接着同一次计算查反例。上面的命令行示例也可以用 `kan replay run.json --to-web` 把原结果留在本机。

打开「我的研究 → 研究程序 → 本机研究」查看保存时的证据，点「编辑程序」调整条件。有文件或文字时，直接用「导入 JSON」或「粘贴 JSON」读取程序和完整结果。详见[条件贡献](docs/condition-audit.md)和[结果复查](docs/replay.md)。

| 研究问题 | 入口 |
|---|---|
| 已有一组筛选条件，哪几条重复剔除了相同样本？ | [原筛选转程序](docs/trend-audit.md) · [逐项与组合对照](docs/condition-audit.md) |
| 变化集中在哪些交易日？同行和产业链有多少成员同步？ | [走势与同行](docs/profiles.md) · [风格与题材](docs/segments.md) |
| 不同日期上，变量关系是否稳定？过去出现过相似路径吗？ | [因子验证](docs/factor-study.md) · [相似案例](docs/similar.md) |
| 怎样复核多次入选与落选、财务披露和外部记录？ | [原池与分组](docs/cohorts.md) · [多季财务与事件](docs/dossier.md) · [自带数据](docs/research-inputs.md) |

## 把问题写成可以复查的条件

比如「收盘突破此前 20 日高点后，5 日内出现缩量回落，之后 5、10、20 日分别怎样变化？」在「我的研究 → 研究程序」查看全部示例，选择「突破后缩量回落」，填入间隔天数 5，修改范围和时间，运行后点开事件看原始数值。程序和结果都可下载。换个问题时，可以只改一条公式。

```bash
kan program --example pullback --event "then(breakout, pullback, 5)" > study.json
kan program study.json --check
kan program study.json --counts-only
```

校验不需要行情，预检只读本机交易日历和相关缓存。运行时默认读取本机缓存。已配置来源且希望补齐缺少的行情时加 `--sync`。历史范围最多 1,260 个交易日。预检发现复权断点时，先核对日期并用同一来源同步复查。看结果时分别核对行情、条件可判、路径完整和模拟成交数。[研究程序手册](docs/programs.md) 介绍公式、横截面对照、取样与路径统计。

## 从上一次的结果继续研究

逐日变化已进入主线。用 `kan follow --help` 确认当前安装包含 `--from-day`。

- 想知道命中数增加时有多少是新面孔，在「研究程序 → 对照、分组与逐股核查」勾选[逐日变化](docs/programs.md#逐日变化)。运行后点一天，选「新增」「持续」或「退出」，可以查看两天的日线，或直接点「追踪这组」。资料缺失、范围变化单列。
- 需要当时的股票范围和行业，展开「市场、财务与研究实验」，选择[按历史时点还原](docs/historical-scope.md)。可同时加入[财报、估值、资金流与跨周期变量](docs/research-inputs.md)。
- 想比较盘后筹码成本与价格，使用下一交易日可见的 [chip 输入](docs/research-inputs.md#盘后筹码)。
- 想检验改动是否稳定，可用[市场环境与参数实验](docs/parameter-research.md)设置多组数值与验证期，再按自己的[成交和成本假设](docs/execution.md)核对每个窗口。
- 想比较改一条公式前后的差异，在第一次计算前点「固定范围」并下载程序。也可用 [`kan program study.json --freeze-scope`](docs/programs.md#固定研究范围) 保留成员、简称和行业。
- 想知道同样的条件在不同行业、月份或换手率区间如何变化，在「研究程序」展开「对照、分组与逐股核查」。
- 想比较 5 日和 20 日，勾选「共同完整样本」，用同时走满两个窗口的事件重新计算。
- 想复查上一次的名单，在「我的研究 → 追踪原名单」导入当时下载的结果，选择观察截止日、窗口和可选的指数或 ETF 基准。

```bash
kan program study.json --plan
kan program study.json --timeline > days.json
kan program study.json --summary > result.json
kan follow result.json --windows 1,5,20 --summary
```

`follow` 固定原名单和原日期。窗口尚未到期时会标明等待。研究程序、趋势筛选和条件对照的结果可跨入口复用，详见[追踪原名单](docs/programs.md#追踪原名单)。

## 先看一个数，再用它筛选

想知道「5 日均线在 20 日均线上方多少」「把过去 20 天分成四段，有几段上涨」时，先在趋势筛选中添加展示列，分别选择均线差和上涨区间数。需要限制结果时再把指标加入条件。两组查询只改了几项阈值时，结果会并排标出差异，完整条件可以展开。

每组最多 32 项条件。可同时查看普通和自由流通换手率、龙虎榜上榜天数、公开游资明细记录天数和触及涨停天数。资料不足会单列，零条记录无法证明某类资金未参与。[查看指标含义和窗口](docs/trend-research.md#可组合的日线指标)。

## 接着上次的名单筛

在「趋势筛选 → 范围与日期」勾选主板、创业板等范围，选择走势、市值或换手率条件。想多看一个指标，用「添加展示列」。该列缺值时仍保留原来的股票。点表头可以按连续天数、连续段累计涨跌幅等数值排序。

「复筛全部命中股」锁定这次的命中名单。接着改日期或换条件，随时可以返回上次筛选。跨天使用可点「下载结果」，下次打开「导入结果复筛」。[AI 也能直接接着这份文件查询](docs/ai-quickstart.md#接着上次的结果筛)。文件包含代码和行情，请只交给你信任的工具。

## 筛完以后

1. 在“趋势筛选”选择指标，填入自己的条件。点“对照条件”，复制一组，只改一个窗口或阈值。
2. 查看共同命中和分歧。点击一只股票对应的“差一项”，查看哪一条没有通过。可在“范围与日期”中选择前一交易日或指定日期，区分新出现、持续、退出和无法核对。
3. 想跟踪当前名单，点“观察这几只股票”后写观察。想验证一组条件，点“核对历史”，使用本次完整范围，确认窗口和日期后运行。
4. 可以直接导入本机 AI 生成的条件文件。点击“复制给 AI”带走问题和参数，也可以下载包含本次全部代码和日期的复查文件。应用不会自动把资料发给模型。

## 从一个现象开始

| 想弄明白什么 | 在慢慢看里怎么做 |
|---|---|
| 这段时间的变化有多普遍？ | 看完整范围的上涨/下跌/持平数量、中位数和收益分布 |
| 是整个市场在变化，还是集中在某些行业？ | 在行业图比较相对原范围的涨跌差与参与变化，点行业看成员和资料覆盖 |
| 变化持续了吗？ | 看固定同一批成员的滚动窗口轨迹，逐日展开数值和分母 |
| 前期和本期发生了什么变化？ | 比较两个相邻等长窗口，查看两段均涨、方向切换、两段均跌与未知成员 |
| 这个观察能否经得起核对？ | 点击分布或变化分组，下钻全部成员，再查看同一截止日的真实日线 |

默认观察窗口为 20 个市场交易日，可改为 5 日或 60 日。它定义统计尺度，没有替你挑选股票、设置组合条件或评分。行业与成员按名称/代码排列，分组下钻必须由你明确选择。

**分母是认识的一部分。** 当前分布使用本窗口完整成员；两段变化只比较两段均完整的同一批成员；历史轨迹又采用每个点均有完整窗口的固定成员。三者分别标明数量，缺失不算下跌或持平。中位数是成员等权的统计量，不是行业指数收益。

## 留下一个观察，下次再核对

在市场观察页点击“写观察”，或选择行业后记录该行业，写下标题和可选的想法。当时的群体统计与全部成员事实一起保存在“我的研究”；当前分组和名称搜索不会悄悄缩小保存范围。

下次打开可以直接读原事实。明确点击复看后，工具保持原成员代码和观察窗口，比较两次都完整的同一批成员。原想法与原事实不被覆盖；资料缺失仍是未知。这样能核对“我当时看到了什么、现在发生了什么变化”，而不把回看结果误当因果或预测能力。

## 从观察继续验证

观察页可以带着完整范围和截止日进入趋势筛选。你明确填写连续涨跌、阳阴线、位置、波段结构或形态参照后，工具才判断哪些成员满足。筛选表格、地图与逐日证据共用计算。

- 连续段区分收盘高于前收与收盘高于开盘，平盘、十字与缺行情会中断相应序列。
- 波段按可调的收盘反向幅度确认，区分转折发生日、确认日与当前未完成段。
- 想核对上涨是否持续，可在「趋势持续性」选取三段区间涨跌幅、均线偏离、剔除两日后的涨跌幅或最大收盘回撤。每项窗口与条件均可独立填写。
- 两日对照区分新出现、持续、退出与无法确认，不把资料丢失当成退出。
- 保存筛选只保存名称与条件；明确核对历史时，才计算事件并保存当次价格证据。

完整口径见[市场观察、趋势筛选与研究](docs/trend-research.md)。

## 交给 AI 和脚本

[多组条件的可运行示例](docs/ai-quickstart.md#多组条件对照)也可直接作为 MCP `kan_experiment` 的输入。

```bash
kan ai --format json                         # 查看研究入口和可离线校验的示例
kan ai --commands --format json              # 读取已安装的完整命令目录
kan experiment request.json --counts-only    # 先比较各组数量，不输出代码
kan experiment request.json --open           # 在本机网页打开条件，确认后再执行
kan discover                                  # 完整范围的市场观察
kan discover --window 5 --industry 通信          # 明确观察窗口与行业
kan discover --as-of 2026-09-29 --format json    # 指定历史日，不冒充今日
kan trend --universe all --up-days 3             # 明确条件后筛选
kan trend --universe all --industry 电子,通信 --show top_list_days:20 --summary  # 核对多行业的展示列和缺口
kan trend --universe all --where min_segment_return_pct:20:gt:0  # 查三个相邻20日区间均收涨
kan study run query.json --format json          # 明确历史研究契约
kan observe list --format json                 # 已保存的观察
kan observe review <观察ID> --format json        # 显式复看原成员
```

```python
from kan.api import DiscoveryQuery, discover_market

result = discover_market(DiscoveryQuery(window=20))
print(result.market.observations)
```

MCP `kan_discover`、HTTP `/api/v1/discovery`、CLI 和 Python 返回同一份群体统计、成员和覆盖。`kan_trend` 与 `kan study` 分别负责明确条件与历史验证；不另外维护 AI 推断的股票结论。

## 数据与使用边界

- 仅使用已完成日线。当前上市名单、当前行业归属用于回溯，不能冒充历史时点全市场。
- 日线按统一复权基准计算；缺失市场交易日不跳过、不填零。数据更新失败保留已有有效文件；短窗口刷新保留已有较长历史，不拼接不同复权基准。
- 无最新日行情时，页面提供显式选择本地主要数据日的操作，不静默改日期。
- 自选、笔记、持仓、命名条件和研究留在本机。数据请求只向所选来源发送必要代码及其凭据，不发送持仓成本、股数或现金。
- 工具描述已发生的事实，不提供股票评级、买卖动作、价格目标或未来概率。历史价格不预示未来，不构成投资建议。

安装与数据连接见[快速开始](docs/china-quickstart.md)，程序接入见[AI 使用说明](docs/ai-quickstart.md)。

## 开发

```bash
uv sync
npm --prefix webui ci
npm --prefix webui run build
uv run kan
```

Python 模块化单体，一套计算核心，多入口薄适配；SQLite 保存用户状态，Parquet 保存行情与显式研究证据。先验证受影响事实与用户主路径，CI 执行一次集成检查；不设硬覆盖率或实现形状门禁。详见[贡献说明](CONTRIBUTING.md)与[架构](docs/architecture.md)。

GNU AGPL v3，详见 [LICENSE](LICENSE)。
