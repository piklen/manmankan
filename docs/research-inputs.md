# 在同一份程序里核对财报、资金、周月线与盘中走势

在[研究程序](programs.md)的 `inputs` 中定义额外的数值。每个键都是公式里的变量名，可以与 `metrics`、`rules`、`market` 和日线字段一起计算、分组或逐股核查。公式中的 `lag(变量,1)` 始终向前移动一个交易日。

例如，研究上周收高的股票中，最新公开的营业收入同比、当日估值、资金净额、开盘半小时和全天的涨跌方向是否同时满足给定条件。以下代码和阈值只用于演示口径。

```json
{
  "universe": "codes",
  "codes": ["000001"],
  "lookback_days": 10,
  "sample_policy": "every",
  "inputs": {
    "营收同比": {"kind": "finance", "field": "or_yoy"},
    "市盈率": {"kind": "valuation", "field": "pe_ttm"},
    "净额": {"kind": "moneyflow", "field": "net_amount"},
    "上周涨幅": {"kind": "period", "period": "week", "field": "return_pct", "window": 1},
    "早盘涨幅": {"kind": "minute", "field": "return_pct", "freq": 5, "start": "09:30", "end": "10:00"}
  },
  "rules": {
    "同向": "早盘涨幅 > 0 and close > open",
    "财务与资金": "营收同比 > 0 and 市盈率 > 0 and 净额 > 0"
  },
  "event": "上周涨幅 > 0 and 同向 and 财务与资金",
  "analysis": {"explain": ["000001"]},
  "paths": {"windows": [1, 3, 5]}
}
```

保存为 `study.json` 后执行以下命令。

```bash
kan program study.json --check
kan program study.json --plan
kan program study.json --sync > result.json
```

校验和预检均不联网。只用已有资料时省略 `--sync`。财报和分钟资料按股票获取，大范围研究可先用日线筛选，再对感兴趣的代码复查。需要估计原条件的历史出现频率时保留当时的研究范围。预检中的逐股缺失日期表示至少一只股票缺少值，停牌、上市前和未披露时也可能缺失。日截面预检检查来源是否具备当日所需列，个别股票的有效性见运行结果。没有日线的股票日不参与判断。

## 口径与单位

| `kind` | `field` | 含义 |
|---|---|---|
| `finance` | `roe`、`netprofit_yoy`、`or_yoy` | 以百分数记录的报告期净资产收益率、归母净利润同比、营业收入同比，取自 [TuShare 财务指标](https://tushare.pro/document/2?doc_id=79) |
| `valuation` | `pe_ttm`、`pb`、`ps_ttm`、`dv_ttm`、`total_mv`、`circ_mv`、`volume_ratio` | [每日指标](https://tushare.pro/document/2?doc_id=32)中的市盈率、市净率、市销率、股息率（%）、总市值和流通市值（万元）、量比 |
| `moneyflow` | `net_amount`、`buy_elg_amount`、`buy_lg_amount`、`buy_md_amount`、`buy_sm_amount` | [个股资金流向](https://tushare.pro/document/2?doc_id=170)中的合计净流入以及特大、大、中、小单的各自净额，单位万元。后四项在本机按买入额减卖出额计算 |
| `period` | `open`、`high`、`low`、`close`、`volume`、`ma_close`、`return_pct` | 从日线合成前若干个已经结束的周或月 |
| `minute` | `open`、`high`、`low`、`close`、`volume`、`amount`、`return_pct`、`amplitude_pct`、`vwap` | 以分钟柱的原始价格聚合区间，量用股，额用元，涨幅和振幅用百分数 |

### 披露日期与历史修订

财报只取公告日早于研究日的记录。先选择当时已披露的最新报告期，再选该报告期的最新公告。晚披露的旧季报修订不会顶替较新的季报。同一公告日和报告期若数值冲突，结果保留缺失。供应商若仅保留修订后的值，无法复原被覆盖的原始记录。

可在一个财务输入里自带 `rows`。此时只读取这些记录，不混入网络或缓存中的财报。下例从 4 月 24 日起可见 5.2，5 月 7 日起可见 5.0，前提是对应日期为交易日。

```json
{
  "kind": "finance",
  "field": "roe",
  "rows": [
    {"symbol": "000001", "end_date": "2026-03-31", "ann_date": "2026-04-23", "value": 5.2},
    {"symbol": "000001", "end_date": "2026-03-31", "ann_date": "2026-05-06", "value": 5.0}
  ]
}
```

### 周线和月线

`period` 填 `week` 或 `month`。不取当日所属的自然周或月，即使当天是该周期最后一个交易日。进入下一个周期时更新。节假日按交易日历处理。窗口内若有缺失日线，则该股票的周期数据保留未知。

`window` 是合成周期数，默认 1，周线最多 52，月线最多 36。开盘取第一日，收盘取最后一日，高低价取整个窗口的最高最低，成交量求和。均价为各周期末收盘价的均值。涨幅以窗口前一个周期末收盘价为基准。计算使用程序的日线价格口径。

### 分钟区间

`start`、`end` 用北京时间，规则为左开右闭，柱标记结束时刻。09:30 到 10:00 的 5 分钟数据需要 09:35、09:40、09:45、09:50、09:55、10:00 共六根柱。区间可以跨午休，自动排除午休。缺一根就保留未知，避免用不完整区间计算涨幅。区间涨幅按末收相对首开计算，振幅为最高减最低后除以首开。均价 `vwap` 是总成交额除以总成交股数。

默认用 [BaoStock](https://www.baostock.com/mainContent?file=localdatafactorInfo.md) 沪深 5 分钟数据，可设 `freq` 为 5、15、30、60。选择 `provider: "tushare"` 使用 [TuShare 股票历史分钟](https://tushare.pro/document/2?doc_id=370)，另支持 1 分钟，`freq: 1` 默认选择该来源。TuShare [分钟权限](https://tushare.pro/document/2?doc_id=234) 单独开通。不会自动换源。分钟柱不复权，和复权日线交叉研究时宜比较同一频率内的相对变化。

自带分钟柱时使用 `rows`，无需选择数据源。以下为合成示例。分钟区间转换成当日输入后，整份程序仍在日线收盘后判断。若条件使用当日收盘数据，不能当作早盘已知的信号。

```json
{
  "kind": "minute",
  "field": "return_pct",
  "freq": 5,
  "start": "09:30",
  "end": "09:40",
  "rows": [
    {"symbol": "000001", "date": "2026-05-07", "time": "09:35", "open": 10, "high": 10.2, "low": 9.8, "close": 10.1, "volume": 500, "amount": 5010},
    {"symbol": "000001", "date": "2026-05-07", "time": "09:40", "open": 10.1, "high": 10.3, "low": 10, "close": 10.2, "volume": 700, "amount": 7130}
  ]
}
```

程序和完整结果可能包含自带的原始记录，分享前请检查数据许可与隐私。
