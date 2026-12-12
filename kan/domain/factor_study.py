"""主事件同日横截面上的因子检验。仅描述样本中因子和后续价格的关系。"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from kan.domain.market_study import StudyModel

FactorPeriod = Literal["all", "train", "validation"]
_Name = Annotated[str, Field(min_length=1, max_length=64)]


class FactorOptions(StudyModel):
    fields: list[_Name] = Field(min_length=1, max_length=32, description="日线字段、命名指标、研究输入或数值步骤")
    buckets: int = Field(default=5, ge=2, le=10, strict=True, description="按事件日因子值由低到高分组，并列不拆分")
    min_members: int = Field(default=3, ge=3, le=10_000, strict=True, description="每日分组、相关系数各自所需的最少有效成员数")
    industry_neutral: bool = Field(default=False, strict=True, description="按事件日行业去均值，单成员行业单列")
    size_field: _Name | None = Field(default=None, description="引用正市值指标的别名，移除同日对数市值的线性影响")
    validation_start: date | None = Field(default=None, description="从此交易日起单列验证样本，跨界窗口仅计入全期")
    pairs: bool = Field(default=False, strict=True, description="另算每对因子在同日共同样本上的数值及秩相关")
    daily: bool = Field(default=False, strict=True, description="列出逐日 IC、各组完整数和均值。精简输出省略此表")

    @model_validator(mode="after")
    def unique_fields(self) -> FactorOptions:
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("因子名称不可重复")
        return self

    def validate_fields(self, numeric_fields: Iterable[str], cap_fields: Iterable[str]) -> None:
        available = set(numeric_fields)
        for name in self.fields:
            if name not in available:
                raise ValueError(f"因子必须引用已声明的数值字段 · {name}")
        if self.size_field is not None and self.size_field not in cap_fields:
            raise ValueError("控制市值需要引用已声明的市值指标别名")


class FactorDistribution(StudyModel):
    days: int = Field(description="可计算的交易日数，各日等权")
    mean: float | None
    std: float | None = Field(description="日值的样本标准差")
    ir: float | None = Field(description="日均值除以日值样本标准差，未年化")
    positive_ratio_pct: float | None = Field(description="严格为正的日值占可计算交易日的百分比")


class FactorBucket(StudyModel):
    bucket: int = Field(description="事件日因子值由低到高，最低组为 1")
    assigned: int = Field(description="按事件日可见资料分组，含等待和缺口")
    complete: int
    pending: int
    missing: int
    days: int = Field(description="当组至少有一条完整路径的交易日数")
    mean_return_pct: float | None = Field(description="先按当日完整成员平均，再对有效交易日等权平均")
    positive_ratio_pct: float | None = Field(description="按日计算完整成员中上涨占比，再对有效交易日等权平均")


class FactorCoverage(StudyModel):
    events: int = Field(description="入样主事件数，等于 missing_factor + missing_control + singleton + usable")
    missing_factor: int
    missing_control: int = Field(description="因子可用但缺少指定行业或正市值的事件数")
    singleton: int = Field(description="按行业去均值时，行业内当日只有自身一名有效成员的事件数")
    usable: int = Field(description="因子和控制项可用的样本，等于 complete + pending + missing")
    complete: int
    pending: int
    missing: int


class FactorResult(FactorCoverage):
    field: str
    window: int
    period: FactorPeriod
    dates: int = Field(description="该时段允许入样的交易日数，含无事件日")
    crossing: int = Field(description="可用样本中按窗口长度跨验证起点的事件数，仅全期有值")
    crossing_complete: int
    too_few: int = Field(description="当日可用成员不足，未分组的可用事件数")
    constant: int = Field(description="当日人数达标但因子无横截面差异，未分组的可用事件数")
    ic: FactorDistribution
    rank_ic: FactorDistribution
    buckets: list[FactorBucket]
    spread_pp: FactorDistribution = Field(description="当日最高组与最低组均有完整路径时的均值差，单位百分点")


class FactorPair(StudyModel):
    left: str
    right: str
    period: FactorPeriod
    dates: int
    events: int
    matched: int = Field(description="两因子同日均可用的事件数，无需后续行情")
    pearson: FactorDistribution
    spearman: FactorDistribution


class FactorDay(FactorCoverage):
    date: date
    field: str
    window: int
    period: Literal["all", "train", "crossing", "validation"]
    ic: float | None
    rank_ic: float | None
    assigned: list[int] = Field(description="各分组的事件日人数，按因子从低到高排列")
    counts: list[int] = Field(description="各分组的完整路径数")
    means_pct: list[float | None] = Field(description="各分组在该日的完整路径涨跌幅均值")
    spread_pp: float | None


class FactorReport(StudyModel):
    fields: list[str]
    windows: list[int]
    buckets: int
    min_members: int
    industry_neutral: bool
    size_field: str | None
    validation_start: date | None
    results: list[FactorResult]
    correlations: list[FactorPair]
    daily: list[FactorDay] = Field(default_factory=list)
    notes: list[str]
