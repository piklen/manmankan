# 将趋势筛选带入研究程序

已有一组筛选条件时，可以直接生成可编辑的[研究程序](programs.md)。每条条件对应一个命名步骤。同一指标的上下限各占一步，指标本身只计算一次。转换只读取定义，不补行情、不运行、不写入研究记录。

## 两种入口

| 想核对什么 | 筛选结果下方的按钮 | CLI 模式 | 从哪里读结果 |
|---|---|---|---|
| 按原条件筛选，核对截止日名单 | 转为研究程序 | `screen` | 截止日名单与 `coverage` |
| 哪一项筛掉了多少样本，移除它后哪些样本会回来 | 核对条件贡献 | `audit` | `analysis.audit.overall` 和各条件的三组对照 |

网页会带入结果实际截止日，并保留原有的范围设置。已有研究草稿时，可先下载原稿，再选择“载入筛选条件”或“保留当前草稿”。两种模式都默认只看截止日，按每个符合条件的交易日入样。要看历史变化，请延长历史范围并填写后续观察窗口，再运行程序。

## 从文件或 AI 调用

可传趋势筛选请求、完整筛选结果或 `kan trend --summary` 输出。仅计数结果缺少原始条件，无法还原。下面是用于演示的请求，可保存为 `query.json`。

```json
{
  "as_of": "2026-12-11",
  "conditions": [
    {"field": "change_pct", "operator": "gt", "value": 0},
    {"field": "change_pct", "operator": "lte", "value": 5},
    {"field": "volume_mean_ratio", "window": 3, "secondary": 5, "operator": "lt", "value": 1}
  ],
  "columns": [{"field": "position", "window": 20}]
}
```

先核对当天名单，再把同一组条件带到一段历史上。

```bash
kan program query.json --from-trend screen > screen.json
kan program screen.json --summary
kan program query.json --from-trend audit --lookback 20 --windows 1,3 > audit.json
kan program audit.json --plan
kan program audit.json --report audit
```

用 MCP `kan_trend_program` 时把同一对象传给 `source`，另传 `mode`、`lookback_days` 和可选的 `windows`。把返回的程序传给 `kan_program`，可先用 `view="check"` 或 `view="plan"` 确认定义与本机数据。Python 入口也接受这三种来源。

```python
import json
from pathlib import Path
from kan.api import TrendProgramRequest, run_program

source = json.loads(Path("query.json").read_text(encoding="utf-8"))
request = TrendProgramRequest(source=source, mode="audit", lookback_days=20, windows=[1, 3])
program = request.to_program()
result = run_program(program)
```

## 怎样对齐命中与未知

- **范围**。使用原请求里的股票池、代码、板块、行业、名称排除和波段参数。使用已生成的结果时，以其中的实际截止日为准。不会将本次的命中代码、搜索框、排序或分页当成研究范围。只导入截止日的条件，原来的 `compare_to` 名单变化仍在趋势筛选里查。若当前名册、自选或行情后来有更新，重新运行可能得到不同结果。
- **筛选模式**。所有条件都成立时命中。任一条件未知时单列，显示列缺值不改变命中。趋势筛选按实际数值比较，研究公式直接比较两个非零数值时容许微小相对误差。为了对齐边界，转换后可能写成 `(指标1 - (5.0)) <= 0`，比较差值和零。
- **贡献模式**。先取有有效收盘价的股票日作为基础事件，附加条件全部保留才对应原筛选命中。只看同一天时，原筛选未知数等于基础行情的 `coverage.missing` 加上条件内的 `analysis.audit.overall.unknown`。此模式的截止日名单是基础事件名单。进入[条件贡献与落选追溯](condition-audit.md)后，可逐项查看先后顺序、只差一项的样本及没有进入基础样本的原因。
- **不支持的输入**。至少需要一个条件。形态距离需要固定参照并排除同日自身。连续段可能只能确定天数下界，趋势筛选可凭下界判定部分比较，研究程序会记为未知。这些情况会提示无法等价转换。条件和显式展示列合计最多 32 个不同指标，超出时请先减少展示列。

研究结果只描述指定条件下的历史样本，不代表未来表现，不构成投资建议。
