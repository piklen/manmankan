"""按明确参照搜索同日或历史案例。距离不包含任何后续表现。"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import Field, model_validator

from kan.domain.market_study import StudyModel

_Scale = Annotated[float, Field(strict=True, gt=0, le=1e12)]


class SimilarOptions(StudyModel):
    reference: str = Field(pattern=r"^[0-9]{6}$", description="研究范围内的参照代码，参照日为程序截止日")
    window: int = Field(ge=2, le=120, strict=True, description="以 N 次复权收盘变化为价格路径")
    mode: Literal["current", "history"] = "history"
    price_scale: _Scale = Field(default=1, description="单日涨跌差多少个百分点算 1 个距离单位")
    volume_scale: _Scale | None = Field(default=None, description="可选。量占各自窗口均量的百分数差，以百分点为尺度")
    fields: dict[str, _Scale] = Field(default_factory=dict, max_length=12, description="截止时点的数值变量与尺度。适合市场环境、行业位置及换手等")
    same_industry: bool = Field(default=False, strict=True)
    limit: int = Field(default=20, ge=1, le=200, strict=True, description="仅在比较距离后截取，未来表现不参与选取")
    one_per_symbol: bool = Field(default=False, strict=True, description="历史中每只股票只取距离最近的一次")
    max_distance: _Scale | None = None

    @model_validator(mode="after")
    def meaningful(self) -> SimilarOptions:
        if self.mode == "current" and self.one_per_symbol:
            raise ValueError("同日搜索每股只有一次，无需 one_per_symbol")
        return self


class MatchEvidence(StudyModel):
    symbol: str
    name: str
    industry: str | None
    date: dt.date
    start_date: dt.date
    fields: dict[str, float]


class MatchOutcome(StudyModel):
    window: int
    status: Literal["complete", "missing"]
    return_pct: float | None


class SimilarCase(MatchEvidence):
    distance: float
    price_rmse_pp: float
    volume_rmse_pp: float | None
    field_deltas: dict[str, float]
    outcomes: list[MatchOutcome]


class SimilarWindow(StudyModel):
    window: int
    complete: int
    missing: int
    positive: int
    negative: int
    flat: int
    median_return_pct: float | None
    mean_return_pct: float | None


class SimilarReport(StudyModel):
    mode: Literal["history", "current"]
    reference: MatchEvidence
    candidates: int
    excluded_time: int = Field(description="命中但窗口或后续路径与参照区间重叠")
    excluded_industry: int
    missing_industry: int
    missing_values: int
    comparable: int
    within_distance: int
    distinct_symbols: int
    returned: int
    truncated: bool
    cases: list[SimilarCase]
    windows: list[SimilarWindow]
    notes: list[str]
