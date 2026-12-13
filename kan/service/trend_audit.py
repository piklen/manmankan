"""将趋势筛选定义转成可编辑的日线程序。只处理定义，不查询行情或重建命中池。"""
from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Literal

from pydantic import Field

from kan.core.event_paths import PathOptions
from kan.domain.condition_audit import ConditionAudit
from kan.domain.market_study import StudyColumn, StudyCondition, StudyModel, TrendScope
from kan.domain.programs import ProgramAnalysis, ResearchProgram
from kan.service.market_study import FIELD_CATALOG
from kan.service.trend_search import TrendSearchQuery, TrendSearchResult
from kan.service.trend_summary import TrendSummary

TrendSource = TrendSearchQuery | TrendSearchResult | TrendSummary
TrendMode = Literal["screen", "audit"]
_LABELS = {str(item["field"]): str(item["label"]) for item in FIELD_CATALOG}
_OPS = {"gte": ">=", "gt": ">", "lte": "<=", "lt": "<", "eq": "=="}


class TrendProgramRequest(StudyModel):
    source: TrendSource = Field(description="原趋势筛选请求、完整结果或含 query 的精简结果。始终使用原筛选范围")
    mode: TrendMode = Field(default="screen", description="screen 将全部条件作为事件；audit 以有行情的股票日为基础核对条件贡献")
    lookback_days: int = Field(default=1, ge=1, le=1260, strict=True, description="含截止日的研究天数，默认只核对截止日")
    windows: list[Annotated[int, Field(strict=True, ge=1, le=120)]] | None = Field(
        default=None, min_length=1, max_length=8, description="可选的后续交易日窗口，不会延后截止日",
    )

    def to_program(self) -> ResearchProgram:
        return trend_program(self.source, mode=self.mode, lookback_days=self.lookback_days, windows=self.windows)


def _rule_name(index: int, condition: StudyCondition) -> str:
    # 名称在多指标、多窗口时仍需可读。独立序号使同一指标的上下界各占一步。
    label = condition.label(_LABELS[condition.field])
    short = re.sub(r"\W+", "_", unicodedata.normalize("NFKC", label)).strip("_")
    return f"条件{index}_{short[:20]}"


def _expression(alias: str, condition: StudyCondition) -> str:
    # 趋势筛选直接比较原始浮点值。程序的关系运算有相对容差，改比较差值的符号才能保留边界。
    op = _OPS[condition.operator]
    if condition.value == 0:
        return f"{alias} {op} 0"
    return f"({alias} - ({condition.value!r})) {op} 0"


def trend_program(
    source: TrendSource, *, mode: TrendMode = "screen", lookback_days: int = 1,
    windows: list[int] | None = None,
) -> ResearchProgram:
    """筛选结果仅取 query 与实际截止日。compare_to 只描述名单变化，不参与当日筛选。"""
    query = source if isinstance(source, TrendSearchQuery) else source.query
    if not query.conditions:
        raise ValueError("请先选择至少一个趋势筛选条件")
    if query.reference:
        raise ValueError("形态距离需要固定参照并排除自身同日窗口，无法等价转为研究程序")
    columns = {item.key: item for item in [*query.conditions, *query.columns]}
    streaks = [item.label(_LABELS[item.field]) for item in columns.values()
               if item.field.endswith("_days") and item.window is None]
    if streaks:
        raise ValueError("连续段可能只有下界，研究程序会视为未知，无法等价转换 · " + "、".join(streaks))
    if len(columns) > 32:
        raise ValueError("筛选条件与展示列合计超过 32 个不同指标，请先减少展示列")
    aliases = {key: f"指标{i}" for i, key in enumerate(columns, 1)}
    metrics = {
        aliases[key]: StudyColumn(field=item.field, window=item.window, secondary=item.secondary)
        for key, item in columns.items()
    }
    rules = {
        _rule_name(i, item): _expression(aliases[item.key], item)
        for i, item in enumerate(query.conditions, 1)
    }
    if mode == "screen":
        title = "趋势筛选 · 核对命中"
        event = " and ".join(rules)
        analysis = None
    elif mode == "audit":
        title = "趋势筛选 · 核对条件贡献"
        event = "close > 0"
        analysis = ProgramAnalysis(only=True, audit=ConditionAudit(rules=list(rules)))
    else:
        raise ValueError("请使用 screen 或 audit 转换模式")
    scope = {key: getattr(query, key) for key in TrendScope.model_fields if key not in {"as_of", "compare_to"}}
    return ResearchProgram(
        **scope, as_of=source.as_of, title=title, lookback_days=lookback_days, sample_policy="every",
        metrics=metrics, rules=rules, event=event, analysis=analysis,
        paths=None if windows is None else PathOptions(windows=windows),
    )
