"""市场研究实验台：一份条件贯通当前匹配与历史事件。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

StudyField = Literal[
    "change_pct", "gap_pct", "body_pct", "return_pct", "position", "low_age",
    "up_days", "down_days", "bull_days", "bear_days", "joint_up_days",
    "previous_up_days", "previous_down_days", "rising_days", "falling_days",
    "amount_yi", "amount_mean_yi", "amount_peak_ratio", "up_down_volume_ratio",
    "prior_high_gap_pct", "high_distance_pct", "low_distance_pct", "higher_high_days",
    "higher_low_days", "range_pct", "volatility_pct", "volume_mean_ratio", "amount_mean_ratio", "ma_gap_abs_pct",
    "volume_ratio", "shape_distance",
    "ma_close", "ma_spread_pct", "ma_change_pct", "positive_segments", "past_return_pct", "return_ex_top_pct",
    "turnover_max_pct", "free_turnover_rate", "free_turnover_mean_pct", "free_turnover_max_pct",
    "top_list_days", "hm_detail_days", "limit_up_touch_days",
    "market_cap_yi", "turnover_rate", "turnover_sum_pct", "turnover_mean_pct",
    "min_segment_return_pct", "ma_bias_pct", "return_ex_top2_pct", "max_drawdown_pct",
    "bull_count", "bear_count", "candle_balance", "trend_slope", "trend_efficiency",
    "swing_structure", "swing_direction", "swing_count",
]


MetricSpec = tuple[StudyField, int | None] | tuple[StudyField, int, int]
EVENT_FIELDS = {"top_list_days", "hm_detail_days", "limit_up_touch_days"}
STRUCTURE_FIELDS = {
    "amount_yi", "amount_mean_yi", "amount_peak_ratio", "up_down_volume_ratio",
    "prior_high_gap_pct", "high_distance_pct", "low_distance_pct", "higher_high_days",
    "higher_low_days", "range_pct", "volatility_pct", "volume_mean_ratio", "amount_mean_ratio", "ma_gap_abs_pct",
}
SECONDARY_PARAMETERS = {
    "volume_mean_ratio": "紧邻此前的对照天数，2–360",
    "amount_mean_ratio": "紧邻此前的对照天数，2–360",
    "ma_gap_abs_pct": "对照均线天数，2–360，与第一窗口不同",
    "ma_spread_pct": "对照均线天数，2–360，与第一窗口不同",
    "ma_change_pct": "均线回溯天数，1–360",
    "positive_segments": "相邻区间段数，2–60，总跨度不超过 1080 个交易日",
    "past_return_pct": "区间截止日向前偏移的交易日数，1–360",
    "return_ex_top_pct": "剔除的交易日数，至少 1 且小于窗口",
}


def metric_key(spec: MetricSpec) -> str:
    if len(spec) == 3:
        return f"{spec[0]}.{spec[1]}.{spec[2]}"
    return f"{spec[0]}.{spec[1]}" if spec[1] is not None else spec[0]


class StudyModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


ListingBoard = Literal["main", "chinext", "star", "bse"]


_BOARD_NAMES = {"main": "主板", "chinext": "创业板", "star": "科创板", "bse": "北交所"}


class MemberSelection(StudyModel):
    """影响成员集合的选项。日期和公式可独立调整。"""

    universe: Literal["all", "personal", "codes"] = "all"
    codes: list[str] = Field(default_factory=list, max_length=10_000)
    industries: list[str] = Field(default_factory=list, max_length=100)
    boards: list[ListingBoard] = Field(default_factory=list, description="按代码段限定板块，多个板块取并集，空数组不限。main 主板，chinext 创业板，star 科创板，bse 北交所")
    exclude_st: bool = Field(default=False, description="按当前上市简称排除 ST、*ST 与退市标记")

    @model_validator(mode="after")
    def validate_scope(self) -> MemberSelection:
        from kan.storage.watchlist_models import _normalize_symbol

        if self.universe == "codes":
            if not self.codes:
                raise ValueError("请至少填写一个股票代码")
            self.codes = list(dict.fromkeys(_normalize_symbol(code) for code in self.codes))
        elif self.codes:
            raise ValueError("仅代码池接受代码列表")
        self.industries = list(dict.fromkeys(item.strip() for item in self.industries if item.strip()))
        self.boards = list(dict.fromkeys(self.boards))
        return self

    def includes_board(self, symbol: str) -> bool:
        from kan.core.retail_facts import market_board

        if not self.boards:
            return True
        board = market_board(symbol)
        return any(board == _BOARD_NAMES[key] for key in self.boards)

    def excludes_name(self, name: str) -> bool:
        return self.exclude_st and ("ST" in name.upper() or "退" in name)


class TrendScope(MemberSelection):
    """一次筛选或多组对照共用相同的股票范围和交易日。"""

    as_of: date | None = None
    compare_to: Literal["previous_session"] | date | None = None
    swing_reversal_pct: float = Field(default=5, gt=0, lt=100)


class StudyColumn(StudyModel):
    """只取指标值时不需要给它虚设一个筛选阈值。"""

    field: StudyField
    window: int | None = Field(default=None, ge=1, le=360, description="区间为 2–360 日。龙虎榜、游资明细、触及涨停天数允许 1 日")
    secondary: int | None = Field(
        default=None, ge=1, le=360,
        description="第二参数。仅以下字段必填：" + "、".join(f"{k}（{v}）" for k, v in SECONDARY_PARAMETERS.items()),
    )

    @model_validator(mode="after")
    def window_matches_field(self) -> StudyColumn:
        needs_window = self.field in SECONDARY_PARAMETERS or (
            self.field in STRUCTURE_FIELDS and self.field != "amount_yi"
        ) or self.field in {
            "ma_close", "turnover_max_pct", "free_turnover_mean_pct", "free_turnover_max_pct",
            "top_list_days", "hm_detail_days", "limit_up_touch_days",
            "return_pct", "position", "low_age", "volume_ratio", "shape_distance",
            "turnover_sum_pct", "turnover_mean_pct",
            "rising_days", "falling_days", "bull_count", "bear_count", "candle_balance",
            "trend_slope", "trend_efficiency", "swing_structure", "swing_direction", "swing_count",
            "min_segment_return_pct", "ma_bias_pct", "return_ex_top2_pct", "max_drawdown_pct",
        }
        if needs_window != (self.window is not None):
            raise ValueError("区间指标与波段因子必须指定窗口；当日指标和连续段不使用窗口")
        if self.window == 1 and self.field not in EVENT_FIELDS:
            raise ValueError("窗口必须是 2 到 360 的整数，事件天数可查 1 日")
        if self.field in SECONDARY_PARAMETERS:
            if self.secondary is None:
                raise ValueError(f"{self.field} 需要第二参数：{SECONDARY_PARAMETERS[self.field]}")
            assert self.window is not None
            if self.field == "positive_segments" and (
                not 2 <= self.secondary <= 60 or self.window * self.secondary > 1080
            ):
                raise ValueError(SECONDARY_PARAMETERS[self.field])
            if self.field in {"ma_spread_pct", "ma_gap_abs_pct"} and self.secondary in {1, self.window}:
                raise ValueError(SECONDARY_PARAMETERS[self.field])
            if self.field in {"volume_mean_ratio", "amount_mean_ratio"} and self.secondary < 2:
                raise ValueError(SECONDARY_PARAMETERS[self.field])
            if self.field == "return_ex_top_pct" and self.secondary >= self.window:
                raise ValueError(SECONDARY_PARAMETERS[self.field])
        elif self.secondary is not None:
            raise ValueError(f"{self.field} 不需要第二参数")
        if self.field == "return_ex_top2_pct" and self.window is not None and self.window < 3:
            raise ValueError("剔除涨幅最大两日后的区间涨跌需要至少 3 个交易日")
        return self

    @property
    def spec(self) -> MetricSpec:
        if self.secondary is not None and self.window is not None:
            return self.field, self.window, self.secondary
        return self.field, self.window

    @property
    def key(self) -> str:
        return metric_key(self.spec)

    def label(self, name: str) -> str:
        """比较原因和终端共用，避免把同一指标的不同参数合并展示。"""
        window, secondary = self.window, self.secondary
        if secondary is None:
            return f"{window}日{name}" if window else name
        if self.field in {"ma_spread_pct", "ma_gap_abs_pct"}:
            return f"{window}日/{secondary}日{name}"
        if self.field in {"volume_mean_ratio", "amount_mean_ratio"}:
            return f"{window}日/此前{secondary}日{name}"
        if self.field == "positive_segments":
            return f"{window}日×{secondary}段{name}"
        if self.field == "return_ex_top_pct":
            return f"{window}日剔除涨幅最高{secondary}日后的涨跌幅"
        if self.field == "ma_change_pct":
            return f"{window}日均线较{secondary}日前变化"
        return f"{secondary}日前截止的{window}日涨跌幅"

    @property
    def history_bars(self) -> int:
        """窗口计算预留的日线根数；连续段的额外历史由研究服务处理。"""
        window = self.window or 1
        if self.field == "min_segment_return_pct":
            return 3 * window + 1
        if self.secondary is not None:
            if self.field in {"ma_spread_pct", "ma_gap_abs_pct"}:
                return max(window, self.secondary)
            if self.field in {"ma_change_pct", "volume_mean_ratio", "amount_mean_ratio"}:
                return window + self.secondary
            if self.field == "past_return_pct":
                return window + self.secondary + 1
            if self.field == "positive_segments":
                return window * self.secondary + 1
        if self.field in {
            "body_pct", "position", "low_age", "bull_count", "bear_count", "candle_balance",
            "swing_structure", "swing_direction", "swing_count",
            "amount_yi", "amount_mean_yi", "amount_peak_ratio", "high_distance_pct", "low_distance_pct", "range_pct",
            "ma_close", "ma_bias_pct", "market_cap_yi", "turnover_rate", "turnover_sum_pct", "turnover_mean_pct",
            "turnover_max_pct", "free_turnover_rate", "free_turnover_mean_pct", "free_turnover_max_pct",
            "top_list_days", "hm_detail_days", "limit_up_touch_days",
        }:
            return window
        return window + 1


class StudyCondition(StudyColumn):
    operator: Literal["gt", "gte", "lt", "lte", "eq"]
    value: float

    @model_validator(mode="after")
    def validate_swing(self) -> StudyCondition:
        if self.field in {"swing_structure", "swing_direction"} and (self.operator != "eq" or self.value not in {-1, 0, 1}):
            raise ValueError("波段结构与方向使用等于比较：-1、0 或 1")
        return self


class StudyReference(StudyModel):
    symbol: str
    as_of: date

    @model_validator(mode="after")
    def normalize_symbol(self) -> StudyReference:
        from kan.storage.watchlist_models import _normalize_symbol

        self.symbol = _normalize_symbol(self.symbol)
        return self


class StudyQuery(StudyModel):
    title: str = Field(default="日线研究", min_length=1, max_length=120)
    universe: Literal["all", "personal", "codes"] = "codes"
    codes: list[str] = Field(default_factory=list, max_length=10_000)
    lookback_days: int = Field(default=120, ge=5, le=1_260)
    as_of: date | None = None
    forward_days: int = Field(default=5, ge=1, le=60)
    sample_policy: Literal["first", "every", "non_overlapping"] = "first"
    conditions: list[StudyCondition] = Field(min_length=1, max_length=32)
    reference: StudyReference | None = None
    swing_reversal_pct: float = Field(default=5, gt=0, lt=100)

    @model_validator(mode="after")
    def validate_scope(self) -> StudyQuery:
        from kan.storage.watchlist_models import _normalize_symbol

        self.title = self.title.strip()
        if not self.title:
            raise ValueError("研究名称不能为空")
        if self.universe == "codes":
            if not self.codes:
                raise ValueError("请至少填写一个股票代码")
            self.codes = list(dict.fromkeys(_normalize_symbol(code) for code in self.codes))
        elif self.codes:
            raise ValueError("全市场或个人池不能同时传入代码列表")
        if any(item.field == "shape_distance" for item in self.conditions) != (self.reference is not None):
            raise ValueError("形态距离必须选择参照股票及日期；其他研究不使用形态参照")
        return self


class StudyRefreshRequest(StudyModel):
    universe: Literal["all", "personal", "codes", "missing_sessions"]
    as_of: date | None = None
    codes: list[str] = Field(default_factory=list, max_length=10_000)
    days: int = Field(default=360, ge=1, le=1_500)

    @model_validator(mode="after")
    def validate_scope(self) -> StudyRefreshRequest:
        if self.universe != "missing_sessions" and (self.as_of is not None or self.days < 2):
            raise ValueError("股票行情更新至少需要 2 日；只有补缺失截面支持指定截止日")
        from kan.storage.watchlist_models import _normalize_symbol

        if self.universe == "codes":
            if not self.codes:
                raise ValueError("请至少填写一个股票代码")
            self.codes = list(dict.fromkeys(_normalize_symbol(code) for code in self.codes))
        elif self.codes:
            raise ValueError("全市场或个人池不能同时传入代码列表")
        return self


class StudyCoverage(StudyModel):
    total_symbols: int = 0
    cached_symbols: int = 0
    missing_symbols: int = 0
    calendar_days: int = 0
    historical_stock_days: int = 0
    valid_stock_days: int = 0
    evaluated_stock_days: int = 0
    matched_stock_days: int = 0
    selected_events: int = 0
    complete_events: int = 0
    pending_events: int = 0
    missing_events: int = 0
    current_evaluated: int = 0
    current_matches: int = 0
    current_missing: int = 0
    self_matches_excluded: int = 0


class StudyMatch(StudyModel):
    symbol: str
    name: str
    date: date
    close: float
    change_pct: float | None = None
    values: dict[str, float | None]
    lower_bounds: list[str] = Field(default_factory=list)


class StudyEvent(StudyModel):
    event_id: str
    symbol: str
    name: str
    event_date: date
    event_close: float
    forward_date: date | None = None
    status: Literal["complete", "pending", "missing"]
    return_pct: float | None = None
    max_return_pct: float | None = None
    min_return_pct: float | None = None
    values: dict[str, float | None]
    lower_bounds: list[str] = Field(default_factory=list)


class StudyBin(StudyModel):
    label: str
    count: int


class StudyDistribution(StudyModel):
    count: int = 0
    positive: int = 0
    negative: int = 0
    flat: int = 0
    positive_ratio_pct: float | None = None
    mean_pct: float | None = None
    median_pct: float | None = None
    p10_pct: float | None = None
    p90_pct: float | None = None
    min_pct: float | None = None
    max_pct: float | None = None
    bins: list[StudyBin] = Field(default_factory=list)


class StudyDiff(StudyModel):
    previous_run_id: str | None = None
    previous_as_of: date | None = None
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    unavailable: list[str] = Field(default_factory=list)


class StudyBar(StudyModel):
    date: date
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None


class SwingPivot(StudyModel):
    date: date
    price: float
    kind: Literal["high", "low"]
    confirmed_at: date


class SwingLeg(StudyModel):
    start_date: date
    start_price: float
    start_confirmed: bool
    extreme_date: date
    extreme_price: float
    direction: Literal["up", "down"]
    return_pct: float
    days: int


class SwingEvidence(StudyModel):
    window: int
    reversal_pct: float
    structure: int | None = None
    structure_broken: bool | None = None
    direction: int | None = None
    pivots: list[SwingPivot] = Field(default_factory=list)
    current: SwingLeg | None = None
    reason: str | None = None


class StudyResult(StudyModel):
    study_id: str
    run_id: str
    query: StudyQuery
    created_at: datetime
    as_of: date
    start_date: date
    universe_note: str
    coverage: StudyCoverage
    distribution: StudyDistribution
    current_matches: list[StudyMatch]
    events: list[StudyEvent]
    events_total: int
    unavailable_symbols: list[str] = Field(default_factory=list)
    reference_bars: list[StudyBar] = Field(default_factory=list)
    reference_source: str | None = None
    diff: StudyDiff = Field(default_factory=StudyDiff)
    warnings: list[str] = Field(default_factory=list)


class StudySummary(StudyModel):
    study_id: str
    title: str
    query: StudyQuery
    created_at: datetime
    last_run_at: datetime
    last_run_id: str
    as_of: date
    current_count: int
    event_count: int


class StudyEventPage(StudyModel):
    run_id: str
    total: int
    offset: int
    limit: int
    items: list[StudyEvent]


class StudyCheck(StudyModel):
    condition: StudyCondition
    actual: float | None = None
    bound: Literal["exact", "at_least"] = "exact"
    matched: bool | None = None


class StudyEvidence(StudyModel):
    run_id: str
    symbol: str
    name: str
    event_date: date
    source: str
    bars: list[StudyBar]
    reference_bars: list[StudyBar] = Field(default_factory=list)
    reference_source: str | None = None
    conditions: list[StudyCheck]
    outcome: StudyEvent | None = None
    swings: list[SwingEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
