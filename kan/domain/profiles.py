"""截止日横向对比和走势证据。选取展示对象不改变同行和原范围的分母。"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from kan.domain.market_study import StudyModel

_Symbol = Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class ProfileOptions(StudyModel):
    columns: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=32, description="额外对比的日线字段、已命名的指标或数值步骤",
    )
    codes: list[_Symbol] = Field(
        default_factory=list, max_length=10_000, description="仅改变展示对象，默认展示截止日命中。可查未命中和范围外代码",
    )
    reference: _Symbol | None = Field(default=None, description="单独对照的股票，不受分页限制。范围外不计算差值")
    windows: list[Annotated[int, Field(ge=1, le=252, strict=True)]] = Field(
        default_factory=lambda: [5, 20, 60], min_length=1, max_length=8,
        description="每项为 N 次收盘变化，完整前后两段需要 2N+1 个连续收盘",
    )
    offset: int = Field(default=0, ge=0, le=10_000, strict=True)
    limit: int = Field(default=20, ge=1, le=200, strict=True, description="只限制逐股结果，同行分母保持不变")
    details: bool = Field(default=True, strict=True, description="逐股展开动能来源、回撤修复及量价证据")
    swings: bool = Field(default=False, strict=True, description="按程序 swing_reversal_pct 拆分已确认波段和未完成段")
    industries: bool = Field(default=False, strict=True, description="另列各行业参与变化与集中度，未开启仍提供个股同行对照")

    @model_validator(mode="after")
    def unique(self) -> ProfileOptions:
        self.columns = list(dict.fromkeys(self.columns))
        self.codes = list(dict.fromkeys(self.codes))
        self.windows = list(dict.fromkeys(self.windows))
        return self

    @property
    def history(self) -> int:
        return 2 * max(self.windows)

    def validate_fields(self, numeric_names: Iterable[str]) -> None:
        names = set(numeric_names)
        for name in self.columns:
            if name not in names:
                raise ValueError(f"对比列必须引用日线字段或已定义的数值变量 · {name}")


class ProfilePosition(StudyModel):
    count: int
    rank: int | None = Field(description="从大到小，并列取最小名次")
    percentile: float | None = Field(description="升序平均秩百分位，至少两项有效")
    median_delta: float | None = Field(description="本值减同组中位数，至少两项有效；涨跌幅差的单位为百分点")


class ProfileColumn(StudyModel):
    value: float | None
    reference_delta: float | None
    scope: ProfilePosition
    industry: ProfilePosition | None


class ProfilePath(StudyModel):
    up_days: int
    down_days: int
    efficiency: float
    volatility_pct: float | None
    best_date: date
    best_day_pct: float
    without_best_pct: float | None
    overnight_pct: float | None
    intraday_pct: float | None
    max_drawdown_pct: float
    peak_date: date | None
    trough_date: date | None
    recovery_date: date | None
    recovery_days: int | None = Field(description="最深回撤谷底至首次收复对应前高的交易日数")
    end_drawdown_pct: float
    volume_days: int = Field(description="窗口内有效成交量天数，不含基日")
    volume_ratio: float | None = Field(description="当日成交量除以前 N 日均量")
    volume_percentile: float | None = Field(description="当日在含当日 N 日内成交量的升序平均秩百分位")
    up_down_volume_ratio: float | None = Field(description="上涨日均量除以下跌日均量，平盘不入组")


class ProfileLeg(StudyModel):
    start_date: date
    end_date: date
    days: int
    return_pct: float
    confirmed_at: date | None = Field(description="结束转折点的确认日，未完成段为空")


class ProfileSwings(StudyModel):
    reversal_pct: float
    direction: int
    structure: int | None
    completed: list[ProfileLeg]
    current: ProfileLeg | None
    current_extreme_date: date | None
    start_confirmed: bool = Field(description="未完成段的起点是否为确认转折")


class ProfileReturnPosition(ProfilePosition):
    paired: int = Field(description="两段均可判断且两段期末同组的人数")
    percentile_change_pp: float | None = Field(description="在同一批可比成员内，本段百分位减前段百分位")


class ProfileWindow(StudyModel):
    window: int
    start_date: date | None
    previous_start_date: date | None
    return_pct: float | None
    previous_return_pct: float | None
    change_pp: float | None = Field(description="最近 N 日涨跌幅减紧邻前 N 日涨跌幅")
    reference_pp: float | None
    scope: ProfileReturnPosition
    industry: ProfileReturnPosition | None
    missing_date: date | None = Field(description="最近 N+1 个收盘中第一个缺口，日历不足时看 start_date")
    path: ProfilePath | None
    swings: ProfileSwings | None


class ProfileRow(StudyModel):
    symbol: str
    name: str | None
    industry: str | None
    in_scope: bool
    matched: bool | None
    close: float | None
    columns: dict[str, ProfileColumn]
    windows: list[ProfileWindow]


class ProfileBreadth(StudyModel):
    window: int
    available: int
    positive: int
    positive_pct: float | None
    median_return_pct: float | None
    relative_pp: float | None = Field(description="行业涨跌幅中位数减原范围中位数，百分点")
    max_gain_share_pct: float | None = Field(description="最大单股正涨幅占同组所有正涨幅之和的百分比，不是指数权重")
    paired: int = Field(description="前后两段均完整且两段期末均在组内的成员数")
    previous_positive_pct: float | None
    current_positive_pct: float | None
    breadth_delta_pp: float | None
    became_positive: int
    ceased_positive: int


class ProfileGroup(StudyModel):
    industry: str | None
    total: int
    evaluated: int
    matched: int
    windows: list[ProfileBreadth]


class ProfileReport(StudyModel):
    as_of: date
    basis: Literal["current", "frozen", "historical"]
    total: int
    matched: int
    unclassified: int
    selected: int = Field(description="分页前请求展示的代码数量，显式代码包括范围外对象")
    offset: int
    limit: int
    truncated: bool
    scope: ProfileGroup
    industries: list[ProfileGroup]
    reference: ProfileRow | None
    rows: list[ProfileRow]
