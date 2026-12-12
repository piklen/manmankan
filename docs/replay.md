# 一次运行，多次复查

研究问题、执行程序和证据可以分别交给不同的人或 AI。下载程序适合修改规则，下载完整结果适合回看原证据。已保存的结果保留当时返回的样本和统计，无法补出未请求的明细。

## 最小示例

下面的命令使用示例基础事件，按本机最近收盘研究。需要已有日线，查看模板和校验语法可离线进行。

```bash
kan program --example audit --event "close > open" > study.json
kan program study.json --check
kan program study.json --plan
kan program study.json --brief --save-run run.json
kan replay run.json --report audit
kan replay run.json --report trace
kan replay run.json --program > pinned.json
kan replay run.json --verify
```

- `--save-run` 把完整结果另存至新文件。即使终端只看统计，文件里也会有代码和逐股证据。它和 `--events-jsonl` 的用途不同，后者导出所有主事件。网页下载的完整结果和 CLI 默认完整输出同样可以直接重读。
- `kan replay run.json` 返回实际截止日、覆盖、生成版本、实验版本和两个 SHA-256 标识。默认只读取文件，不查询行情。可用 `--brief`、`--summary`、`--counts-only` 或 `--report` 取其中一个视图。保存文件时未启用的分析需重新运行程序。
- `--program` 提取定义，并将 `as_of` 设为原结果的实际截止日。原程序没有指定日期时，仍按当时收盘复算。核对原股票池应在首次运行前使用 [固定范围](programs.md#固定研究范围) 或 [历史时点名册](historical-scope.md)。
- `--verify` 用当前本机资料重新计算，返回 `identical` 和发生差异的顶层字段 `changed`，包括成员、数值、分析、明细和提示。相同退出 0，有差异退出 1，无法读取或复算退出 2。不会同步数据。软件版本单列，不计入结果比较。这里核对的是规范化后返回的证据，不保存全部原始行情，不保证资料来源真实。缺口补齐、名单变化、数据修订或计算差异都可能改变它。
- 分页用 `kan replay run.json --page codes --offset 0 --limit 10`。改用 `current` 看截止日实际值，`events` 看原文件中已生成的历史明细。按 `next_offset` 继续，直到它为 `null`。历史明细可能只保存了一部分，注意区分 `stored` 和 `events_total`。

## 在网页接着看

运行 `kan replay run.json --to-web` 把结果留在本机工作台，或在首次执行时直接用 `kan program study.json --to-web`。打开同一数据目录下的「我的研究 → 研究程序 → 本机研究」，选择记录。列表已打开时可点「刷新列表」。

也可用「导入 JSON」或「粘贴 JSON」打开程序（最多 4 MiB）或完整结果（最多 64 MiB）。支持单份 JSON 代码块和校验通过的程序响应。概览和单项报告没有完整证据，无法作为结果导入。

打开结果时只展示保存的内容，标明「尚未复算」。已有草稿可选择保留。点「编辑程序」调整条件，点「运行程序」才使用本机资料重新计算。下载或分享前请核对股票池、来源和私人笔记。

## 留下研究问题和反证

可选的顶层 `note` 随程序与完整结果保存，完全不参与计算。网页展开「研究备注与版本」可编辑问题、实验版本与反证条件。资料出处按文字保存，不解析外部链接。

```json
{
  "note": {
    "question": "新增的收涨条件能否改变同一批阳线样本的分布？",
    "revision": "2",
    "counterevidence": "比较被剔除后仍上涨的记录，另查验证时段。",
    "sources": ["前次结果的 result_sha256 或数据版本说明"]
  },
  "event": "close > open",
  "sample_policy": "every",
  "lookback_days": 20,
  "metrics": {"日变化": {"field": "change_pct"}},
  "rules": {"收涨": "日变化 > 0"},
  "paths": {"windows": [3]},
  "analysis": {"only": true, "audit": {
    "rules": ["收涨"], "trace": {"status": "removed", "window": 3, "outcome": "positive"}
  }}
}
```

## Python 与 MCP

```python
import json
from pathlib import Path
from kan.api import read_result, replay_output, result_receipt

record = json.loads(Path("run.json").read_text(encoding="utf-8"))
result = read_result(record)
print(result_receipt(result))
print(replay_output(record, report="trace"))
```

MCP `kan_replay` 接收完整 `record` 对象或[临时编号](mcp.md#沿用同一次运行)。提取定义用 `view="definition"`，复算用 `view="verify"`。已有追溯页用 `view="trace"`。大文件在本机直接用 CLI 取一项，避免把全部明细传给模型。分享研究示例优先保留可独立运行的定义、时间口径、缺失处理和预期分母，剔除私人记录及无权转发的资料。
