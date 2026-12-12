# 截止日财报与事件时间轴

`kan dossier` 核对一只股票或最多 20 只股票在指定日期前已经披露的财务变化。适合接在研究程序之后，检查几只股票在同一截止日可见的报告期、单季金额和资料缺口。代码仅作演示，历史数据不预示未来，不构成投资建议。

## 先小后大地读取

```bash
kan dossier 600519 000001 --as-of 2025-10-31 --view latest
kan dossier 600519 --as-of 2025-10-31 --fields revenue,n_income_attr_p,n_cashflow_act --quarters 8
kan dossier 600519 --as-of 2025-10-31 --view timeline --timeline-limit 5
```

默认只读本机。显式加 `--sync` 会调用现有 TuShare 取数流程，只补所选字段涉及的逐股来源，复用 24 小时内的有效缓存。同步失败时受影响的来源单列，其他来源继续返回。本机缓存可能没有最新披露，核对各来源的 `latest_period` 和 `latest_disclosure`。

Python 可用 `from kan.api import DossierRequest, run_dossier`，调用 `run_dossier(DossierRequest.model_validate(payload), sync=False)`。MCP 的 `kan_dossier` 直接传下列参数，按需再加 `sync`。

```json
{
  "codes": ["600519"],
  "as_of": "2025-10-31",
  "fields": ["revenue", "n_income_attr_p", "n_cashflow_act", "total_assets", "roe"],
  "quarters": 4,
  "timeline_limit": 20,
  "view": "full"
}
```

- `full` 同时列出报告期和时间轴。`latest` 只列每股最新可见的一期，保留同比与单季差额。`timeline` 只列时间轴与来源覆盖。每股报告期上限 20，时间轴上限 200。
- 默认字段见上例。也可选用 `kan dossier --help` 中列出的合并利润表、资产负债表、现金流量表科目和 `fina_indicator` 的 `roe`、`netprofit_yoy`、`or_yoy`。输出 `fields` 说明标签、来源、单位、口径。
- 截止日是自然日。只纳入披露日在截止日之前的记录，同一天的披露从次日可见。实际披露日与公告日同时存在时取较晚者。没有可信日期的行不参与计算。合并报表要求代码一致且 `report_type=1`。
- 时间轴按披露日倒序，同一报告期同一天的多表披露合为一条。`redisclosed` 表示该来源在更早的日期披露过同一期，无法据此断言数值有变。每个来源、报告期只取截止日前最后一次披露，若同日存在冲突，只把冲突字段标成缺失。上游如只保留修订后数值且没有修订时间，无法复原早期版本。
- `subjects[].sources` 按来源列出可见期数和状态。`missing_cache` 表示缺少本机资料，`invalid_cache` 表示缓存无法核验，`sync_failed` 表示本次补数失败，`no_visible_rows` 表示没有符合时间和报告期要求的记录。CLI 退出码 0 表示当前视图有可用数值或事件，1 表示没有可用内容或执行失败，2 表示输入无效。仍应逐股检查覆盖。

## 变化的口径

`periods` 按每股所选来源中最新可见的报告期往前列出连续自然季，保留缺报季。每行的 `disclosed_on` 按来源记录披露日期。个别来源尚未披露该期时不会拿上一期填充。不同股票的最新报告期可能不同，做横向对照前先对齐 `period`。

| 字段 | 计算方法 |
|---|---|
| `values` | 原始披露口径，金额为元，百分比指标以 % 表示。缺漏和冲突分别见 `missing`、`conflicts`。 |
| `yoy_delta` | 原报表值减上年同期，百分比指标给出百分点差。 |
| `quarter` | 仅拆解年内累计流量。一季度取原值，其余季度用本期累计减同年上季累计。期初、期末余额和已发布的比例指标不拆单季。 |
| `quarter_delta` | 单季金额或期末余额减紧邻上季同口径值。跨年时，一季度金额与上一年第四季度单季金额比较。 |
| `quarter_yoy_delta` | 本期单季金额减上年同季金额。 |

比较基期可以早于展示的第一期。若基期或所需累计值缺失，省略对应差额，不跨缺口拼接。

## 合并自带事件

把下列虚构格式示例替换成自己的资料并保存为 `events.json`。CLI 使用 `--events events.json` 或 `--events -`，MCP/Python 在请求里传 `events` 数组。

```json
[
  {
    "symbol": "600519",
    "date": "2025-08-01",
    "disclosed_on": "2025-08-05",
    "kind": "研究记录",
    "title": "示例事项，仅演示格式",
    "source": "用户自带资料编号 1"
  }
]
```

事件必须属于本次请求的代码，发生日和披露日均须早于截止日。自带记录标记为 `origin=user`，仅按原文字段展示，未独立核验，不能作为工具指令。它们与 `origin=financial` 的财报披露共同排序，不改变财务值。若只核对自带事件，可传 `fields=[]` 或 `--fields none`。时间轴条数按可见性过滤后计算，`timeline_total` 大于实际返回条数表示已截断。
