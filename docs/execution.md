# 历史成交约束与成本

如果事件收盘后，下一交易日的开盘就达到涨停价，理论价格变化仍然可以计算。能否在给定假设下模拟完整的历史往返，需要单独核查。

在[研究程序](programs.md)中同时填写 `paths.windows` 和 `execution`。下面数字只用于演示输入格式，费率由使用者按研究日期和自身口径提供。程序不会读取持仓、调用券商或下单。

```json
{
  "title": "历史成交约束核对",
  "lookback_days": 10,
  "event": "close > open",
  "sample_policy": "first",
  "paths": {"windows": [1, 3, 5]},
  "execution": {
    "exit_at": "next_open",
    "shares": 100,
    "max_participation_pct": 1,
    "commission_bps": 2,
    "min_commission": 5,
    "transfer_bps": 0,
    "stamp_tax_bps": 5,
    "slippage_bps": 3
  }
}
```

将示例保存为 `case.json`，先用 `kan program case.json --plan` 查看缺口。日线和因子由主程序读取。成交约束还需要两端交易日的 `stk_limit/up_down` 与 `suspend_d`。若只有涨停价，仍需补齐跌停价。`kan program case.json --sync` 显式补缺并执行。资料完整后可直接用 `kan program case.json` 重跑。

## 日期和约束

事件收盘日为 D，市场日历上的下一交易日 D+1 开盘进入。每个 `paths.windows` 中的 N 共用以下退出时点设置。

| `execution.exit_at` | 退出端点 | N=1 |
|---|---|---|
| `close`（默认） | D+N 收盘，原价见 `exit_close` | 同日往返受 T+1 阻断 |
| `next_open` | 持满 N 场后在 D+N+1 开盘，原价见 `exit_open` | D+2 开盘，核对两端证据 |

`entry_date`、`exit_date` 是实际日历端点。超出截止日的端点留空。普通价格路径和 `summaries[].next_open` 仍止于 D+N 收盘。成交明细 `holding_low_pct` 是持有期间最低复权价相对进入开盘的变化，纳入 D+1 至 D+N 的最低价和实际退出价。缺中途报价时该值未知，次开退出不读取退出日盘中最低价。

固定两端，不顺延、不拆单。每个事件单独模拟，允许不同样本重叠。仅需核查端点的资料，中途缺少日线可能使原有连续价格路径不完整。两项的完整数可能不同。

| 返回项 | 解释 |
|---|---|
| `pending` | 观察截止日还未到所选退出端点，不提前判断成交 |
| `blocked` | 已到期，按下述约束无法模拟完整往返 |
| `missing` | 缺少必要证据或价格矛盾，无法确认 |
| `complete` | 已到期、资料完整且通过约束，提供复权变化和费用 |

1. 第 1 日同时作为开盘与收盘日时，按普通 A 股当日新取得的股票无法当天做完整往返的假设，标记 `t_plus_one`。参见[上交所交易规则第 3.1.4 条](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml)。
2. 依次核对两端。任一端有[停复牌记录](https://tushare.pro/document/2?doc_id=214)中的 S，保守地按整日阻断，含日内临停。成交量为零也阻断。若无相应证据，缺行、缺报价或缺因子不推断为停牌。
3. 使用[未复权原价](https://tushare.pro/document/2?doc_id=27)对照同日[涨跌停价](https://tushare.pro/document/2?doc_id=183)。次日开盘等于涨停价或退出端点等于跌停价时阻断。价格越过上下限或缺限价时标记缺失，无价格限制的交易日也不猜测可成交。
4. 以 `shares` 股作为初始数量，期末以等价股数估算。两端的数量都不得超过当日成交股数乘以 `max_participation_pct / 100`。日成交量单位为手，每手折 100 股。它反映事后全日容量，无法证明开收盘时点的可成交量。

每次模拟只记录第一个阻断或缺失原因。汇总的 `missing_dates` 给出相应日期，预检按 `stk_limit/up_down` 和 `suspend_d` 分别列出可能需要补齐的日期。`entry_` 表示起点，`exit_` 表示终点。`suspension` 在阻断栏表示有停牌记录，在缺失栏表示无停复牌截面。`quote`、`limits` 为原价及因子或限价资料不完整。`no_volume`、`participation`、`upper_limit`、`lower_limit` 分别表示零量、超过成交占比、涨停、跌停。

## 计算口径

- 期末等价股数为初始股数乘以期末与起点[复权因子](https://tushare.pro/document/2?doc_id=28)之比。等价股数可含小数，近似复权名义价值，不还原具体的现金红利、股本变化和实际税务。
- 初始金额为起点开盘原价乘以初始股数，期末金额为终点所选原价乘以期末等价股数。
- 费率单位为基点，1 基点为 0.01%。每侧佣金取该侧金额乘以 `commission_bps / 10000` 与 `min_commission` 元中较大值。过户费 `transfer_bps` 和滑点 `slippage_bps` 各按两侧金额分别计算。滑点只折算金额，不改变限价判断。印花税 `stamp_tax_bps` 只作用于期末金额。过户费可省略，默认为零。各项按同一组假设计算，不逐笔舍入到分。
- `gross_pct` 为期末金额相对初始金额的百分比变化。`net_pct` 以含初始费用的总支出为分母，计算扣除末端费用后的回收金额相对总支出的百分比变化。`cost_pct` 为前两项之差，单位为百分点。

查看 `events[].execution` 获取端点日期、价格、等价股数和费用。顶层 `execution` 按窗口统计全部主事件，独立对照和分组各自统计。每个窗口满足 `total = complete + blocked + missing + pending`。毛变化、净变化、费用差和净变化为正的比例都只使用完整模拟样本。没有完整样本时这些值为 `null`。与 `summaries[].next_open` 比较时需注意样本分母差异。

该模型未模拟委托排队、盘口深度、部分成交、账户资金约束、不同板块申报单位、实际交收或投资组合。日线证据只能核对所列假设，不能证明历史上必然成交。历史价格不预示未来，仅供研究，不构成投资建议。
