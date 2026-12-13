"""条件贡献与落选追溯。基础事件先入样，再在同一批股票日上核对附加条件。"""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field, model_validator

from kan.core.event_paths import PathOptions
from kan.core.formulas import Plan
from kan.domain.market_study import StudyModel

AuditMode = Literal["standalone", "funnel", "marginal"]


class AuditTraceQuery(StudyModel):
    codes: list[str] = Field(
        default_factory=list, max_length=50, description="逐股排查，可包括范围外或未入样的代码。留空只查已入样的主事件",
    )
    dates: list[dt.date] = Field(default_factory=list, max_length=1260, description="研究区间内的市场交易日，留空包括整个区间")
    rule: str | None = Field(default=None, min_length=1, max_length=64, description="只看一项条件。留空看所有审查条件合取")
    mode: AuditMode = Field(default="standalone", description="单独加入、依次加入或其余都通过后加入。后两种需指定 rule")
    status: Literal["all", "kept", "removed", "unknown", "unselected"] = Field(
        default="all", description="当前视角下的保留、剔除、未知，或主事件未入样（需 codes）",
    )
    window: int | None = Field(default=None, ge=1, le=120, strict=True, description="选择 paths.windows 内的一个窗口")
    outcome: Literal["positive", "flat", "negative", "pending", "missing"] | None = Field(
        default=None, description="按窗口结果复查反例，不影响任何统计。需 window",
    )
    offset: int = Field(default=0, ge=0, le=12_600_000, strict=True)
    limit: int = Field(default=25, ge=1, le=500, strict=True)

    @model_validator(mode="after")
    def validate_query(self) -> AuditTraceQuery:
        from kan.storage.watchlist_models import _normalize_symbol

        self.codes = list(dict.fromkeys(_normalize_symbol(s) for s in self.codes))
        self.dates = sorted(set(self.dates))
        if self.mode != "standalone" and not self.rule:
            raise ValueError("追溯漏斗或边际影响需要指定 rule")
        if self.status == "unselected" and not self.codes:
            raise ValueError("排查未入样的主事件请指定 codes")
        if self.outcome and not self.window:
            raise ValueError("按后续结果查反例需指定 window")
        if self.outcome and self.status == "unselected":
            raise ValueError("主事件未入样时不统计后续结果")
        return self


class ConditionAudit(StudyModel):
    rules: list[str] = Field(min_length=1, max_length=32, description="附加审查条件，按顺序引用命名布尔步骤。主事件应为加条件前的基础范围")
    detail: Literal["all", "standalone", "funnel", "marginal", "counts"] = Field(
        default="all", description="哪些逐项视角需要窗口明细。counts 仅留各项计数，整体窗口不变",
    )
    pairs: bool = Field(default=False, strict=True, description="另列每两条条件在共同可判断样本中的重复剔除情况")
    trace: AuditTraceQuery | None = None

    @model_validator(mode="after")
    def unique_rules(self) -> ConditionAudit:
        if len(set(self.rules)) != len(self.rules):
            raise ValueError("审查条件不可重复")
        if self.trace and self.trace.rule and self.trace.rule not in self.rules:
            raise ValueError("追溯的 rule 必须列在审查条件中")
        return self

    def check(self, plan: Plan, paths: PathOptions | None) -> None:
        for name in self.rules:
            if name not in plan.rules or not plan.rules[name].boolean:
                raise ValueError(f"审查条件必须引用命名布尔步骤 · {name[:64]}")
        if self.trace and self.trace.window and (not paths or self.trace.window not in paths.windows):
            raise ValueError("追溯窗口必须列在 paths.windows 中")

    def check_dates(self, dates: list[dt.date]) -> None:
        if self.trace:
            invalid = sorted(set(self.trace.dates).difference(dates))
            if invalid:
                raise ValueError(f"追溯日期 {invalid[0]} 不在本次研究区间的市场交易日内")


class AuditStats(StudyModel):
    complete: int
    pending: int
    missing: int
    positive: int
    positive_ratio_pct: float | None
    mean_return_pct: float | None
    median_return_pct: float | None


class AuditWindow(StudyModel):
    window: int
    known: AuditStats = Field(description="当前对照池中可判定的保留与剔除两组之和")
    kept: AuditStats
    removed: AuditStats
    unknown: AuditStats = Field(description="筛选条件未知，单列路径且不参与差值")
    positive_delta_pp: float | None = Field(description="保留组减去可判断原池的上涨占比差，百分点")
    mean_delta_pp: float | None = Field(description="保留组减去可判断原池的平均涨跌幅差，百分点")
    median_delta_pp: float | None = Field(description="保留组减去可判断原池的涨跌幅中位数差，百分点")


class AuditComparison(StudyModel):
    total: int = Field(description="这一步的全部股票日，等于 kept + removed + unknown")
    kept: int
    removed: int
    unknown: int
    windows: list[AuditWindow]


class RuleAudit(StudyModel):
    name: str
    standalone: AuditComparison = Field(description="只加此条件")
    funnel: AuditComparison = Field(description="前面条件都明确通过后加入此条件")
    marginal: AuditComparison = Field(description="其他条件都明确通过后加回此条件，removed 是仅此项未通过的样本")


class RuleOverlap(StudyModel):
    left: str
    right: str
    known: int
    unknown: int
    both_kept: int
    both_removed: int
    only_left_removed: int
    only_right_removed: int
    overlap_pct: float | None = Field(description="在共同可判断事件内，两者都剔除的数量占至少一项剔除数量的百分比")


class AuditTraceWindow(StudyModel):
    window: int
    status: Literal["complete", "pending", "missing"]
    return_pct: float | None


class AuditTraceRow(StudyModel):
    symbol: str
    date: dt.date
    name: str | None
    industry: str | None
    in_scope: bool
    eligible: bool
    matched: bool | None = Field(description="基础事件是否成立，未知或范围外为空")
    sampled: bool = Field(description="是否进入基础样本，独立于附加条件")
    status: Literal["kept", "removed", "unknown", "unselected", "unreached"] = Field(
        description="指定视角的分组。unselected 表示基础未入样。unreached 表示未进入该步对照池",
    )
    reason: str | None
    failed: list[str] = Field(description="所有明确不满足的审查条件，按声明顺序")
    unknown: list[str] = Field(description="所有无法判断的审查条件，按声明顺序")
    values: dict[str, float | bool | None]
    peer_counts: dict[str, int]
    windows: list[AuditTraceWindow]


class AuditTracePage(StudyModel):
    total: int
    offset: int
    truncated: bool
    rows: list[AuditTraceRow]


class AuditReport(StudyModel):
    overall: AuditComparison = Field(description="在已入样的主事件上合取全部审查条件，有任一未知时单列")
    rules: list[RuleAudit]
    pairs: list[RuleOverlap]
    trace: AuditTracePage | None = None
