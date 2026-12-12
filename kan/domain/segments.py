"""自定义的题材、产业链与风格分组。组间可交叉，同一组内只计一次。"""
from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from kan.domain.market_study import StudyModel

_Name = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^\S(?:.*\S)?$")]


class SegmentPeriod(StudyModel):
    code: str = Field(pattern=r"^[0-9]{6}$")
    start: dt.date
    end: dt.date | None = None


class SegmentDefinition(StudyModel):
    rule: _Name | None = Field(default=None, description="引用已有布尔步骤，按当日取值判断成员身份")
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)] | None = None
    members: list[SegmentPeriod] | None = Field(
        default=None, min_length=1, max_length=100_000,
        description="自带完整名册，必须注明 source。start、end 均包含，end 留空持续生效。",
    )

    @model_validator(mode="after")
    def check_definition(self) -> SegmentDefinition:
        if self.rule is not None:
            if self.source is not None or self.members is not None:
                raise ValueError("按布尔步骤划分的组不能同时指定成员或外部来源")
            return self
        if not self.members or not self.source:
            raise ValueError("请引用布尔步骤，或同时提供成员有效区间和来源")
        ends: dict[str, dt.date] = {}
        for row in sorted(self.members, key=lambda item: item.start):
            if row.end and row.end < row.start:
                raise ValueError("分组成员的结束日不能早于生效日")
            if row.code in ends and row.start <= ends[row.code]:
                raise ValueError("同组内同一代码的生效区间不能重叠")
            ends[row.code] = row.end or dt.date.max
        return self


class SegmentOptions(StudyModel):
    groups: dict[_Name, SegmentDefinition] = Field(min_length=1, max_length=32)
    window: int = Field(default=1, strict=True, ge=1, le=120, description="截至每个交易日收盘的滚动涨跌幅窗口")
    market: list[_Name] = Field(default_factory=list, max_length=12, description="用于同日对照的市场环境变量别名")
    daily: bool = Field(default=False, strict=True, description="返回回看期逐日分组统计")
    overlaps: bool = Field(default=False, strict=True, description="返回截止日各组两两交集与并集")

    @model_validator(mode="after")
    def size(self) -> SegmentOptions:
        if sum(len(group.members or ()) for group in self.groups.values()) > 100_000:
            raise ValueError("所有分组的自带成员区间合计最多 100000 条")
        self.market = list(dict.fromkeys(self.market))
        return self

    @property
    def history(self) -> int:
        return self.window

    def validate_fields(self, boolean_names: Iterable[str], market_names: Iterable[str]) -> None:
        steps, markets = set(boolean_names), set(market_names)
        for group in self.groups.values():
            if group.rule is not None and group.rule not in steps:
                raise ValueError(f"分组必须引用已定义的布尔步骤 · {group.rule}")
        for name in self.market:
            if name not in markets:
                raise ValueError(f"分组的市场对照必须引用 market 中的变量 · {name}")


class SegmentStats(StudyModel):
    total: int = Field(description="当日明确属于此组且在研究范围内的成员数")
    unknown: int = Field(description="研究范围内无法判断分组条件的股票数")
    outside: int = Field(description="自带名册当日生效但不在研究范围内的股票数")
    evaluated: int
    matched: int
    available: int
    positive: int
    positive_pct: float | None
    median_return_pct: float | None
    relative_pp: float | None = Field(description="组内中位涨跌幅减同日原范围中位涨跌幅")
    max_gain_share_pct: float | None
    paired: int = Field(description="本日、前一个研究交易日均在组内且两个滚动窗口均完整的成员数")
    became_positive: int
    ceased_positive: int
    breadth_delta_pp: float | None = Field(description="同一批可比成员的上涨占比较前一交易日变化")


class SegmentLink(StudyModel):
    field: str
    days: int
    relative_correlation: float | None
    breadth_correlation: float | None


class SegmentSummary(StudyModel):
    name: str
    source: str
    rule: str | None
    expression: str | None
    latest: SegmentStats
    valid_days: int
    stronger_days: int
    mean_relative_pp: float | None
    mean_positive_pct: float | None
    links: list[SegmentLink]


class SegmentOverlap(StudyModel):
    left: str
    right: str
    known: int
    intersection: int
    union: int
    overlap_pct: float | None


class SegmentDay(StudyModel):
    date: dt.date
    eligible: bool
    scope: SegmentStats
    market: dict[str, float | None]
    groups: dict[str, SegmentStats]


class SegmentReport(StudyModel):
    as_of: dt.date
    first_date: dt.date
    days: int
    basis: Literal["current", "frozen", "historical"]
    window: int
    scope: SegmentStats
    market: dict[str, float | None]
    groups: list[SegmentSummary]
    overlaps: list[SegmentOverlap] = Field(default_factory=list)
    daily: list[SegmentDay] = Field(default_factory=list)
    notes: list[str]
