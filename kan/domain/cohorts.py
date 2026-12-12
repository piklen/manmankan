"""按原日期和原名单核对多批分组，理由与反证只用于回看。"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from kan.domain.market_study import StudyModel

_Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]
_Name = Annotated[str, Field(min_length=1, max_length=64)]
_Text = Annotated[str, Field(min_length=1, max_length=2000)]


class CohortEvidence(StudyModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    reason: _Text | None = Field(default=None, description="当时的分组依据，原样保留")
    counterevidence: _Text | None = Field(default=None, description="当时已知的反证或疑点，原样保留")


class CohortGroup(CohortEvidence):
    codes: list[_Code] = Field(max_length=10_000, description="这批原池中的一组代码。可与其他组重叠，空数组表示本日该组为空")
    evidence: dict[_Code, CohortEvidence] = Field(default_factory=dict, description="可选，给该批原池中的个别成员记录理由或反证")

    @model_validator(mode="after")
    def unique_codes(self) -> CohortGroup:
        if len(set(self.codes)) != len(self.codes):
            raise ValueError("同一组内代码不能重复")
        return self


class CohortBatch(StudyModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    date: dt.date = Field(description="原名单的事件日，从当日收盘起算")
    pool: list[_Code] = Field(min_length=1, max_length=10_000, description="该日分组前的完整原池，含未分入任何组的成员")
    groups: dict[_Name, CohortGroup] = Field(min_length=1, max_length=32, description="同名组跨日汇总，不同组可共享成员")

    @model_validator(mode="after")
    def check_members(self) -> CohortBatch:
        scope = set(self.pool)
        if len(scope) != len(self.pool):
            raise ValueError("同一原池内代码不能重复")
        for name, group in self.groups.items():
            if not name.strip() or name.strip() != name:
                raise ValueError("组名不能为空或含首尾空白")
            if not scope.issuperset(group.codes) or not scope.issuperset(group.evidence):
                raise ValueError("分组和逐股记录中的代码必须属于当日原池")
        return self


class CohortRequest(StudyModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    as_of: dt.date | None = Field(default=None, description="统一观察截止日，默认最近已收盘交易日")
    windows: list[Annotated[int, Field(strict=True, ge=1, le=120)]] = Field(
        default_factory=lambda: [1, 3, 5, 10, 20], min_length=1, max_length=8, description="原名单收盘后的市场交易日数",
    )
    batches: list[CohortBatch] = Field(min_length=1, max_length=252, description="每个事件日一批原池和分组")

    @model_validator(mode="after")
    def check_batches(self) -> CohortRequest:
        dates = {batch.date for batch in self.batches}
        if len(dates) != len(self.batches):
            raise ValueError("每个交易日只能提供一批名单，请合并当日的分组")
        if self.as_of and self.as_of < max(dates):
            raise ValueError("观察截止日不能早于任何一批事件日")
        if len(set(self.windows)) != len(self.windows):
            raise ValueError("观察窗口不能重复")
        return self


class CohortPath(StudyModel):
    window: int
    status: Literal["complete", "pending", "missing"]
    end_date: dt.date | None = None
    missing_date: dt.date | None = Field(default=None, description="首个行情缺口，可能在事件日")
    return_pct: float | None = None
    max_drawdown_pct: float | None = Field(default=None, description="含事件日的完整窗口按收盘计算的最大回撤")


class CohortMember(StudyModel):
    close: float | None = Field(description="本次读取的事件日复权收盘，缺失时仍计入原池和各组")
    paths: list[CohortPath]


class CohortBatchResult(CohortBatch):
    outcomes: dict[str, CohortMember] = Field(description="按原池代码索引，同一日同一成员只列一次")


class CohortCoverage(StudyModel):
    dates: int
    symbols: int = Field(description="跨批去重的股票数")
    observations: int = Field(description="各批原池成员数之和，同一代码不同日期分别计数")
    missing_start: int = Field(description="事件日无有效行情的股票日数，各窗口均计入缺失")
    ungrouped: int = Field(description="未分入任何组的股票日数")
    overlapping: int = Field(description="同时属于至少两组的股票日数，每个股票日只计一次")


class CohortOverlap(StudyModel):
    left: str
    right: str
    dates: int = Field(description="两组都声明的日期数，含空组")
    left_total: int
    right_total: int
    shared: int = Field(description="仅统计两组都声明的日期，同日同时属于两组的股票日数")


class CohortSample(StudyModel):
    total: int = Field(description="原成员次数，等于 complete + missing + pending")
    complete: int
    missing: int
    pending: int
    positive: int
    positive_ratio_pct: float | None = Field(description="仅在完整成员中统计上涨占比")
    mean_return_pct: float | None = Field(description="对完整成员逐次等权计算收盘变化")


class CohortDayWindow(CohortSample):
    window: int


class CohortGroupDay(CohortDayWindow):
    remainder: CohortSample = Field(description="同日原池扣除本组的全部其余成员")
    vs_pool_pp: float | None = Field(description="本组与同日原池的均值差，单位百分点")
    vs_remainder_pp: float | None = Field(description="本组与同日余组的均值差，无完整对照时为 null")


class CohortDay(StudyModel):
    date: dt.date
    pool: list[CohortDayWindow]
    groups: dict[str, list[CohortGroupDay]]


class CohortEqualWeight(StudyModel):
    days: int = Field(description="至少一名成员路径完整的日期数")
    mean_pct: float | None = Field(description="先在同日完整成员内等权，再对可用日期等权")
    median_pct: float | None
    positive_ratio_pct: float | None = Field(description="同日等权均值严格大于零的日期占比")
    full_days: int = Field(description="原成员非空且全部路径完整的日期数")
    full_mean_pct: float | None = Field(description="只对原成员全部完整的非空日期等权")


class CohortDifference(StudyModel):
    days: int = Field(description="同日两侧均有完整成员的配对日期数")
    mean_pp: float | None = Field(description="先逐日相减，再对配对日期等权，单位百分点")
    positive_ratio_pct: float | None = Field(description="均值差严格为正的配对日期占比")


class CohortWindow(CohortDayWindow):
    dates: int = Field(description="实际声明的日期数，含空组和没有完整样本的日期")
    equal_weight: CohortEqualWeight


class CohortGroupWindow(CohortWindow):
    remainder: CohortSample = Field(description="在本组声明日汇总各日原池扣除本组后的余组")
    vs_pool: CohortDifference
    vs_remainder: CohortDifference


class CohortStats(StudyModel):
    as_of: dt.date
    windows: list[int]
    coverage: CohortCoverage
    pool: list[CohortWindow]
    groups: dict[str, list[CohortGroupWindow]]
    overlaps: list[CohortOverlap]
    warnings: list[str]


class CohortSummary(CohortStats):
    daily: list[CohortDay]


class CohortResult(CohortSummary):
    batches: list[CohortBatchResult]
