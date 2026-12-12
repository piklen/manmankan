"""历史研究范围。内联名册按自然日闭区间生效，区间外不参与计算。"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from kan.domain.market_study import StudyModel


class MemberPeriod(StudyModel):
    code: str = Field(pattern=r"^[0-9]{6}$")
    start: date
    end: date | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    industry: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None


class HistoricalScopeOptions(StudyModel):
    periods: list[MemberPeriod] | None = Field(
        default=None, min_length=1, max_length=100_000,
        description="不传则按数据源历史记录还原。传入完整名册时，所有区间含起止两日，结束日留空表示持续有效。",
    )

    @model_validator(mode="after")
    def validate_periods(self) -> HistoricalScopeOptions:
        ends: dict[str, date] = {}
        for row in sorted(self.periods or (), key=lambda x: x.start):
            if row.end and row.end < row.start:
                raise ValueError("历史名册的结束日不能早于开始日")
            if row.code in ends and row.start <= ends[row.code]:
                raise ValueError("同一股票的历史名册区间不能重叠")
            ends[row.code] = row.end or date.max
        return self
