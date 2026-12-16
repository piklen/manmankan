"""当前趋势筛选：只读缓存、共用指标，不创建历史研究。"""

from __future__ import annotations

import datetime
import math
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any, Literal, cast
from uuid import uuid4

import numpy as np
import pandas as pd
from pydantic import Field, field_validator, model_validator

from kan.domain.market_study import (
    EVENT_FIELDS,
    StudyBar,
    StudyCheck,
    StudyColumn,
    StudyCondition,
    StudyField,
    StudyModel,
    StudyReference,
    SwingEvidence,
    metric_key,
)
from kan.domain.market_study import (
    ListingBoard as ListingBoard,
)
from kan.domain.market_study import (
    TrendScope as TrendScope,
)
from kan.service.market_study import (
    FIELD_CATALOG,
    cached_history_reader,
    cached_reference_history,
    calculate_metrics,
    evaluate_values,
    prepare_reference,
    reference_sessions,
    resolve_market_calendar,
    resolve_study_members,
    swing_evidence,
)


class TrendSearchQuery(TrendScope):
    conditions: list[StudyCondition] = Field(default_factory=list, max_length=32)
    columns: list[StudyColumn] = Field(default_factory=list, max_length=32, description="只补充展示指标，不作为筛选条件，缺值仍保留该股")
    reference: StudyReference | None = None

    @field_validator("industries")
    @classmethod
    def validate_industry_items(cls, names: list[str]) -> list[str]:
        if any(not name.strip() for name in names):
            raise ValueError("行业名称不能为空，请检查 --industry 或 industries 中的空项")
        return names

    @model_validator(mode="after")
    def validate_reference(self) -> TrendSearchQuery:
        if any(item.field == "shape_distance" for item in self.columns):
            raise ValueError("形态距离须在筛选条件中指定参照股票及日期")
        self.columns = list({item.key: item for item in self.columns}.values())
        if any(item.field == "shape_distance" for item in self.conditions) != (self.reference is not None):
            raise ValueError("形态距离必须选择参照股票及日期；其他筛选不使用形态参照")
        return self


class TrendSegment(StudyModel):
    direction: Literal["up", "down", "flat"]
    days: int
    bound: Literal["exact", "at_least"]
    start_date: datetime.date
    base_date: datetime.date
    return_pct: float


class TrendPricePoint(StudyModel):
    date: datetime.date
    close: float | None


class IntervalReturn(StudyModel):
    window: int
    base_date: datetime.date
    end_date: datetime.date
    return_pct: float | None


class TrendSearchRow(StudyModel):
    symbol: str
    name: str
    industry: str | None = None
    date: datetime.date
    close: float
    change_pct: float | None
    values: dict[str, float | None]
    lower_bounds: list[str]
    positions: dict[str, float | None]
    returns: dict[str, float | None]
    interval_returns: list[IntervalReturn] = Field(default_factory=list)
    current_segment: TrendSegment | None = None
    source: str
    price_basis: str | None = None
    price_basis_date: datetime.date | None = None
    gap_dates: list[datetime.date]
    sparkline: list[TrendPricePoint]


class TrendSearchMissing(StudyModel):
    symbol: str
    name: str
    reason: str


class TrendSearchCoverage(StudyModel):
    total: int
    evaluated: int
    matched: int
    missing: int
    self_matches_excluded: int = 0
    excluded_st: int = 0


ColumnStatus = Literal["empty_scope", "no_matches", "all_missing", "partial", "complete"]


class TrendColumnCoverage(StudyModel):
    status: ColumnStatus
    available: int
    missing: int
    zero: int

    @classmethod
    def from_counts(cls, total: int, available: int, zero: int, *, display: bool = False) -> TrendColumnCoverage:
        status: ColumnStatus
        if not total:
            status = "no_matches" if display else "empty_scope"
        elif not available:
            status = "all_missing"
        elif available < total:
            status = "partial"
        else:
            status = "complete"
        return cls(status=status, available=available, missing=total - available, zero=zero)


class TrendSearchIndustry(StudyModel):
    name: str
    total: int


class TrendComparisonSnapshot(StudyModel):
    matched: bool | None
    close: float | None = None
    conditions: list[StudyCheck] = Field(default_factory=list)
    reason: str | None = None


class TrendComparisonRow(StudyModel):
    symbol: str
    name: str
    industry: str | None = None
    status: Literal["entered", "continued", "exited", "uncertain"]
    previous: TrendComparisonSnapshot
    current: TrendComparisonSnapshot


class TrendComparisonCoverage(StudyModel):
    comparable: int = 0
    entered: int = 0
    continued: int = 0
    exited: int = 0
    unchanged: int = 0
    uncertain: int = 0
    excluded: int = 0


class TrendSearchComparison(StudyModel):
    as_of: datetime.date
    coverage: TrendComparisonCoverage = Field(default_factory=TrendComparisonCoverage)
    rows: list[TrendComparisonRow] = Field(default_factory=list)
    excluded_rows: list[TrendSearchMissing] = Field(default_factory=list)


class TrendSearchResult(StudyModel):
    query: TrendSearchQuery
    as_of: datetime.date
    coverage: TrendSearchCoverage
    condition_coverage: dict[str, TrendColumnCoverage] = Field(default_factory=dict)
    common_data_date: datetime.date | None = None
    common_data_count: int = 0
    rows: list[TrendSearchRow]
    missing_rows: list[TrendSearchMissing]
    scope_codes: list[str]
    industries: list[TrendSearchIndustry]
    warnings: list[str]
    comparison: TrendSearchComparison | None = None


class TrendEvidenceBar(StudyBar):
    change_pct: float | None = None
    body_pct: float | None = None


class TrendSearchEvidenceRequest(StudyModel):
    query: TrendSearchQuery
    symbol: str
    at: datetime.date | None = None


class TrendSearchEvidence(StudyModel):
    query: TrendSearchQuery
    as_of: datetime.date
    row: TrendSearchRow
    bars: list[TrendEvidenceBar]
    reference_bars: list[StudyBar] = Field(default_factory=list)
    reference_source: str | None = None
    conditions: list[StudyCheck]
    swings: list[SwingEvidence] = Field(default_factory=list)
    warnings: list[str]


_BASE_FIELDS: list[tuple[StudyField, int | None]] = [
    ("change_pct", None), ("body_pct", None),
    ("up_days", None), ("down_days", None), ("bull_days", None), ("bear_days", None),
    ("joint_up_days", None), ("previous_up_days", None), ("previous_down_days", None),
    *(("position", window) for window in (30, 60, 180)),
    *(("return_pct", window) for window in (5, 20, 60)),
]


def _number(value: Any) -> float | None:
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _industries() -> dict[str, str]:
    from kan.data.industry_map import load_cached_sw_l1_map

    return load_cached_sw_l1_map()


def cached_industry_names(*, sync: bool = False) -> set[str]:
    if sync:
        from kan.service.market_study import refresh_market_directory

        refresh_market_directory()
    return set(_industries().values())


def _check_industries(names: list[str], directory: dict[str, str]) -> None:
    """按全市场目录核对名称，指定板块或代码池内可以恰好没有该行业。"""
    if not directory:
        raise ValueError("--industry 缺少本机行业归属，请先更新行业目录")
    known = set(directory.values()) | {"未分类"}
    unknown = [name for name in names if name not in known]
    if unknown:
        raise ValueError(f"本机行业目录中找不到 {'、'.join(unknown)}，请核对行业名。--industry 可用逗号分隔或重复传入，JSON 请逐项填写")


def _scope(query: TrendScope) -> tuple[list[tuple[str, str]], dict[str, str], list[TrendSearchIndustry]]:
    members = resolve_study_members(query.universe, query.codes)
    if query.boards:
        members = [(symbol, name) for symbol, name in members if query.includes_board(symbol)]
    industries = _industries()
    counts: dict[str, int] = {}
    for symbol, _name in members:
        industry = industries.get(symbol, "未分类")
        counts[industry] = counts.get(industry, 0) + 1
    choices = [TrendSearchIndustry(name=name, total=count) for name, count in sorted(counts.items())]
    if query.industries:
        if not industries and any(item != "未分类" for item in query.industries):
            raise ValueError("--industry 行业归属不可用，请更新行业目录")
        members = [(symbol, name) for symbol, name in members if industries.get(symbol, "未分类") in query.industries]
    return members, industries, choices


def _trend_scope(
    query: TrendScope,
) -> tuple[list[tuple[str, str]], dict[str, str], list[TrendSearchIndustry], int]:
    members, industries, choices = _scope(query)
    excluded_st = 0
    if query.exclude_st:
        if query.universe != "all" and members:
            # 自选名称可由用户自定义，风险标记仅按当前全市场上市简称核验。
            listed_names = dict(resolve_study_members("all", []))
            members = [(code, listed_names.get(code, code)) for code, _ in members]
        kept = [(code, name) for code, name in members if not query.excludes_name(name)]
        excluded_st = len(members) - len(kept)
        members = kept
    return members, industries, choices, excluded_st


def _trend_sessions(
    fields: Sequence[StudyColumn], sessions: list[datetime.date], compared_at: datetime.date | None, *,
    sync: bool = False,
) -> list[datetime.date]:
    # 只读展示允许用已有 180 日位置。补数只取显式条件的必要交易日，不为可选展示触网。
    count = max((item.history_bars for item in fields), default=180)
    streaks = [item for item in fields if isinstance(item, StudyCondition) and item.field.endswith("_days") and item.window is None]
    if streaks:
        def threshold(previous: bool) -> int:
            return max((min(len(sessions), math.ceil(max(0, item.value))) for item in streaks
                        if item.field.startswith("previous_") == previous), default=0)
        count = max(count, threshold(True) + threshold(False) + 2)
    if not sync:
        count = max(180, count)
    current = sessions[-count:]
    if compared_at is None:
        return current
    end = sessions.index(compared_at) + 1
    if sync:
        # 两个相距很远的截止日，网络只补各自窗口。证据未覆盖的连续段仍按下界显示。
        return sorted(set(current) | set(sessions[max(0, end - count):end]))
    return sessions[max(0, end - count):]


def prepare_cached_history(symbol: str, sessions: list[datetime.date]) -> pd.DataFrame:
    return cached_history_reader([symbol], sessions, raw_sessions=sessions[-180:])(symbol)


def sync_trend_history(query: TrendSearchQuery, *, directory_ready: bool = False) -> dict:
    return _sync_scope(query, [*query.conditions, *query.columns], directory_ready=directory_ready)


def _sync_scope(query: TrendScope, fields: Sequence[StudyColumn], *, directory_ready: bool = False) -> dict:
    """只补条件及显式展示列所需的截面。两日对照共用同一交易日历。"""
    from kan.data.ohlc_history import fetch_missing_facts
    from kan.service.market_study import sync_market_metrics

    if not directory_ready and (query.universe == "all" or query.exclude_st or query.industries):
        from kan.service.market_study import refresh_market_directory

        refresh_market_directory()
    if isinstance(query, TrendSearchQuery) and query.industries:
        _check_industries(query.industries, _industries())
    sessions, as_of = resolve_market_calendar(query.as_of)
    sessions = [day for day in sessions if day <= as_of]
    compared_at = _comparison_date(query, sessions, as_of)
    required = set(_trend_sessions(fields, sessions, compared_at, sync=True))
    if isinstance(query, TrendSearchQuery) and query.reference:
        required.update(_reference_sessions(query, sessions))
    summary = fetch_missing_facts(sorted(required))
    points = [as_of, compared_at] if compared_at else [as_of]
    sync_market_metrics([(item.field, item.window) for item in fields], sessions, points)
    return summary


def _trend_reader(
    codes: list[str], sessions: list[datetime.date], fields: Sequence[StudyColumn],
    compared_at: datetime.date | None,
) -> Callable[[str], pd.DataFrame]:
    from kan.service.market_study import with_market_metrics

    raw = _trend_sessions(fields, sessions, compared_at)
    read = cached_history_reader(codes, sessions, raw_sessions=raw)
    points = [sessions[-1], compared_at] if compared_at else [sessions[-1]]
    return with_market_metrics(read, [(item.field, item.window) for item in fields], sessions, points)


def _checks_at(conditions: list[StudyCondition], metrics: pd.DataFrame, exact: pd.DataFrame, days: list[datetime.date]) -> dict[datetime.date, list[StudyCheck]]:
    """保留完整窗口计算指标，只对请求的一个或两个日期应用阈值。"""
    checks: dict[datetime.date, list[StudyCheck]] = {day: [] for day in days}
    if not conditions:
        return checks
    positions = [metrics.index.get_loc(day) for day in days]
    values = metrics.to_numpy(dtype=float)[positions]
    bounds = exact.to_numpy(dtype=bool)[positions]
    for condition in conditions:
        key = condition.key
        actual = values[:, metrics.columns.get_loc(key)]
        precise = bounds[:, exact.columns.get_loc(key)]
        hits, known = evaluate_values(condition, actual, precise)
        for i, day in enumerate(days):
            checks[day].append(StudyCheck(
                condition=condition, actual=_number(actual[i]),
                bound="exact" if precise[i] else "at_least",
                matched=bool(hits[i]) if known[i] else None,
            ))
    return checks


def _read_trend_frame(
    read: Callable[[str], pd.DataFrame], symbol: str, name: str, exclude_st: bool,
    cutoffs: Counter[datetime.date],
) -> pd.DataFrame:
    if exclude_st and (not name.strip() or name == symbol):
        raise ValueError("缺少当前上市简称，无法核对 ST 或退市标记")
    frame = read(symbol)
    valid_dates = frame.index[frame.valid]
    if len(valid_dates):
        cutoffs[valid_dates[-1]] += 1
    return frame


def _comparison_date(query: TrendScope, sessions: list[datetime.date], as_of: datetime.date) -> datetime.date | None:
    if query.compare_to is None:
        return None
    if query.compare_to == "previous_session":
        if len(sessions) < 2:
            raise ValueError("交易日历没有可用的上一交易日")
        return sessions[-2]
    if query.compare_to >= as_of or query.compare_to not in sessions:
        raise ValueError("对照日必须是早于截止日的已完成市场交易日")
    return query.compare_to


_DEFINITIONS = {item["field"]: item for item in FIELD_CATALOG}
_COMPARISONS = {"gte": "≥", "gt": ">", "lte": "≤", "lt": "<", "eq": "="}


def _snapshot(frame: pd.DataFrame, day: datetime.date, checks: list[StudyCheck]) -> TrendComparisonSnapshot:
    if day not in frame.index or not frame.at[day, "valid"]:
        return TrendComparisonSnapshot(matched=None, reason="截止日缺少有效行情")
    unknown, failed = [], []
    for check in checks:
        definition = _DEFINITIONS[check.condition.field]
        label = check.condition.label(str(definition["label"]))
        if check.matched is None:
            detail = (f"仅能确认至少 {check.actual:g}{definition['unit']}，无法核对当前条件"
                      if check.actual is not None and check.bound == "at_least" else "缺少所需行情")
            if check.condition.field in EVENT_FIELDS:
                detail = "交易日行情或同日事件资料不完整"
            if check.condition.field == "swing_structure":
                sample = frame.loc[:day].tail(check.condition.window)
                if len(sample) == check.condition.window and sample.valid.all():
                    detail = "尚不足两组已确认波峰与波谷，无法判断结构"
            unknown.append(f"{label}：{detail}")
        elif not check.matched:
            bound = "至少 " if check.bound == "at_least" else ""
            failed.append(f"{label} {bound}{check.actual:g}{definition['unit']}，要求 {_COMPARISONS[check.condition.operator]} {check.condition.value:g}{definition['unit']}")
    return TrendComparisonSnapshot(
        matched=None if unknown else not failed, close=float(frame.at[day, "close"]),
        conditions=checks, reason="；".join(unknown or failed) or None,
    )


TrendChange = Literal["entered", "continued", "exited", "unchanged", "uncertain"]


def _record_change(
    coverage: TrendComparisonCoverage, previous: TrendComparisonSnapshot, current: TrendComparisonSnapshot,
) -> TrendChange:
    status: TrendChange
    if previous.matched is None or current.matched is None:
        status = "uncertain"
    else:
        coverage.comparable += 1
        if not previous.matched and not current.matched:
            status = "unchanged"
        else:
            status = "continued" if previous.matched and current.matched else "entered" if current.matched else "exited"
    setattr(coverage, status, getattr(coverage, status) + 1)
    return status


def _record_comparison(comparison: TrendSearchComparison, query: TrendSearchQuery, as_of: datetime.date, symbol: str, name: str, industry: str | None, previous: TrendComparisonSnapshot, current: TrendComparisonSnapshot) -> None:
    coverage = comparison.coverage
    if query.reference and query.reference.symbol == symbol and query.reference.as_of in {comparison.as_of, as_of}:
        coverage.excluded += 1
        comparison.excluded_rows.append(TrendSearchMissing(symbol=symbol, name=name, reason=f"参照自身 {query.reference.as_of} 窗口不参与两日变化判断"))
        return
    status = _record_change(coverage, previous, current)
    if status == "unchanged":
        return
    comparison.rows.append(TrendComparisonRow(symbol=symbol, name=name, industry=industry, status=status, previous=previous, current=current))


def _segment(frame: pd.DataFrame, metrics: pd.DataFrame, exact: pd.DataFrame) -> TrendSegment | None:
    change = _number(metrics.change_pct.iloc[-1])
    if change is None:
        return None
    direction: Literal["up", "down", "flat"] = "up" if change > 0 else "down" if change < 0 else "flat"
    key = "up_days" if change > 0 else "down_days"
    count = int(metrics[key].iloc[-1]) if change else 0
    base = len(frame) - max(count, 1) - 1
    return TrendSegment(
        direction=direction, days=count,
        bound="exact" if not change or exact[key].iloc[-1] else "at_least",
        start_date=frame.index[base + 1], base_date=frame.index[base],
        return_pct=float((frame.close.iloc[-1] / frame.close.iloc[base] - 1) * 100),
    )


def _row(symbol: str, name: str, industry: str | None, frame: pd.DataFrame, metrics: pd.DataFrame, exact: pd.DataFrame) -> TrendSearchRow:
    from kan.core.returns import rolling_segment_returns

    latest = metrics.iloc[-1]
    intervals: list[IntervalReturn] = []
    for key in latest.index:
        if not key.startswith("min_segment_return_pct."):
            continue
        window = int(key.split(".")[1])
        if len(frame) < 3 * window + 1:
            continue
        tail = frame.iloc[-(3 * window + 1):]
        values = rolling_segment_returns(tail.close.to_numpy(), tail.valid.to_numpy(), window)[:, -1]
        intervals.extend(
            IntervalReturn(window=window, base_date=tail.index[i * window], end_date=tail.index[(i + 1) * window],
                           return_pct=_number(value))
            for i, value in enumerate(values)
        )
    return TrendSearchRow(
        symbol=symbol, name=name, industry=industry, date=frame.index[-1], close=float(frame.close.iloc[-1]),
        change_pct=_number(latest.change_pct),
        values={key: _number(value) for key, value in latest.items()},
        lower_bounds=[key for key in exact.columns if pd.notna(latest[key]) and not exact[key].iloc[-1]],
        positions={str(window): _number(latest[f"position.{window}"]) for window in (30, 60, 180)},
        returns={str(window): _number(latest[f"return_pct.{window}"]) for window in (5, 20, 60)},
        current_segment=_segment(frame, metrics, exact), interval_returns=intervals,
        source=" / ".join(dict.fromkeys(frame.loc[frame.valid, "_source"].astype(str))) or "local_cache",
        price_basis=frame.attrs.get("price_basis"), price_basis_date=frame.attrs.get("price_basis_date"),
        gap_dates=list(frame.index[~frame.valid]),
        sparkline=[TrendPricePoint(date=day, close=_number(value)) for day, value in frame.close.tail(20).items()],
    )


def _reference_sessions(query: TrendSearchQuery, sessions: list[datetime.date]) -> list[datetime.date]:
    assert query.reference is not None
    return reference_sessions(query.reference, query.conditions, sessions, sessions[-1])


def _reference(query: TrendSearchQuery, sessions: list[datetime.date], as_of: datetime.date) -> tuple[np.ndarray | None, list[StudyBar], str | None]:
    if query.reference is None:
        return None, [], None
    raw = cached_reference_history(query.reference, query.conditions, sessions, as_of)
    return prepare_reference(query.reference, query.conditions, sessions, as_of, raw)


def _swing_display_fields(query: TrendSearchQuery) -> list[tuple[StudyField, int | None]]:
    fields: tuple[StudyField, ...] = ("swing_structure", "swing_direction", "swing_count")
    windows = sorted({item.window for item in (*query.conditions, *query.columns) if item.field in fields and item.window is not None})
    return [(field, window) for window in windows for field in fields]


def search_trends(query: TrendSearchQuery) -> TrendSearchResult:
    """同一当前成员范围、同一复权缓存；一次读取同时核对两个日期。"""
    members, industries, choices, excluded_st = _trend_scope(query)
    if query.industries:
        _check_industries(query.industries, industries)
    sessions, as_of = resolve_market_calendar(query.as_of, cache_only=True)
    sessions = [day for day in sessions if day <= as_of]
    compared_at = _comparison_date(query, sessions, as_of)
    comparison = TrendSearchComparison(as_of=compared_at) if compared_at else None
    reference_prices, _reference_bars, _reference_source = _reference(query, sessions, as_of)
    cutoffs: Counter[datetime.date] = Counter()
    self_matches = 0
    rows: list[TrendSearchRow] = []
    missing: list[TrendSearchMissing] = []
    points = [as_of, compared_at] if compared_at else [as_of]
    swing_fields = _swing_display_fields(query)
    requested = [*query.conditions, *query.columns]
    condition_keys = dict.fromkeys(item.key for item in query.conditions)
    available: Counter[str] = Counter()
    zeros: Counter[str] = Counter()
    fields = [*(item.spec for item in requested), *swing_fields]
    if not query.conditions:
        fields = [*_BASE_FIELDS, *fields]
    read = _trend_reader([symbol for symbol, _ in members], sessions, requested, compared_at)
    for symbol, name in members:
        try:
            frame = _read_trend_frame(read, symbol, name, query.exclude_st, cutoffs)
            available_points = [day for day in points if day in frame.index and frame.at[day, "valid"]]
            point_checks: dict[datetime.date, list[StudyCheck]] = {}
            if available_points:
                metrics, exact = calculate_metrics(frame, fields, reference_prices, swing_reversal_pct=query.swing_reversal_pct, swing_points=available_points)
                point_checks = _checks_at(query.conditions, metrics, exact, available_points)
            current = _snapshot(frame, as_of, point_checks.get(as_of, []))
            previous = _snapshot(frame, compared_at, point_checks.get(compared_at, [])) if compared_at else current
            if current.matched:
                if query.reference and query.reference.symbol == symbol and query.reference.as_of == as_of:
                    self_matches += 1
                else:
                    if query.conditions:
                        # 只给当前匹配补展示指标；变化列表复用两日条件值，不重复完整行情结果。
                        remaining = [(field, window) for field, window in _BASE_FIELDS if (f"{field}.{window}" if window else field) not in exact]
                        if remaining:
                            more_metrics, more_exact = calculate_metrics(frame, remaining, reference_prices)
                            metrics = metrics.join(more_metrics[[key for key in more_metrics if key not in metrics]])
                            exact = exact.join(more_exact[[key for key in more_exact if key not in exact]])
                        display_fields = [*_BASE_FIELDS, *fields]
                        keys = list(dict.fromkeys(metric_key(spec) for spec in display_fields))
                        metrics, exact = metrics[keys], exact[keys]
                    rows.append(_row(symbol, name, industries.get(symbol), frame, metrics, exact))
        except (ValueError, OSError) as exc:
            current = previous = TrendComparisonSnapshot(matched=None, reason=str(exc))
        # 同一指标可设置上下界。只统计当前日的实际值，每只股票每个指标计一次。
        if current.conditions:
            for key, value in {check.condition.key: check.actual for check in current.conditions}.items():
                if value is not None:
                    available[key] += 1
                    if value == 0:
                        zeros[key] += 1
        if current.matched is None:
            missing.append(TrendSearchMissing(symbol=symbol, name=name, reason=current.reason or "资料不足"))
        if comparison:
            _record_comparison(comparison, query, as_of, symbol, name, industries.get(symbol), previous, current)
    warnings = ["使用本机的上市名单与行业归属，更新全市场数据可刷新资料。仅匹配明确条件，不代表推荐。"]
    condition_coverage = {
        key: TrendColumnCoverage.from_counts(len(members), available[key], zeros[key])
        for key in condition_keys
    }
    absent = [key for key, stats in condition_coverage.items() if stats.status == "all_missing"]
    if absent:
        warnings.append(f"筛选条件 {'、'.join(absent)} 在范围内全部 {len(members)} 只股票中缺值，无法判断是否符合。若缺少行情或辅助资料，可加 --sync 尝试补齐。")
    if comparison:
        warnings.append("两日使用本次同一股票范围与当前缓存的统一复权基准；不是与上次运行存档比较。资料不足不计为新出现或已退出。")
    if query.reference:
        warnings.append("形态距离使用明确参照窗口；参照自身同日窗口已排除，不是推荐评分。")
        if compared_at and query.reference.as_of > compared_at:
            warnings.append("固定形态参照晚于对照日；两日对照是事后形态检索，不是当时可执行的筛选或回测。")
    if missing:
        warnings.append(f"{len(missing)} 只资料或条件证据不足，未将其视为不符合条件；具体原因见无法判断列表。")
    return TrendSearchResult(
        query=query, as_of=as_of, condition_coverage=condition_coverage,
        coverage=TrendSearchCoverage(total=len(members), evaluated=len(members) - len(missing), matched=len(rows), missing=len(missing), self_matches_excluded=self_matches, excluded_st=excluded_st),
        common_data_date=max(cutoffs, key=lambda day: (cutoffs[day], day)) if cutoffs else None,
        common_data_count=max(cutoffs.values(), default=0),
        rows=rows, missing_rows=missing, scope_codes=[symbol for symbol, _ in members], industries=choices, warnings=warnings, comparison=comparison,
    )


def trend_search_evidence(query: TrendSearchQuery, symbol: str, at: datetime.date | None = None) -> TrendSearchEvidence:
    """保留本次固定参照，核对当前日或对照日；图证不包含选中日期之后的行情。"""
    from kan.storage.watchlist_models import _normalize_symbol

    symbol = _normalize_symbol(symbol)
    sessions, as_of = resolve_market_calendar(query.as_of, cache_only=True)
    sessions = [day for day in sessions if day <= as_of]
    compared_at = _comparison_date(query, sessions, as_of)
    point = at or as_of
    if point not in {as_of, compared_at}:
        raise ValueError("图证日期必须是本次截止日或对照日")
    names = dict(resolve_study_members("codes", [symbol]))
    reference_prices, reference_bars, reference_source = _reference(query, sessions, as_of)
    requested = [*query.conditions, *query.columns]
    read = _trend_reader([symbol], sessions, requested, compared_at)
    frame = read(symbol).loc[:point]
    if frame.empty or frame.index[-1] != point or not frame.valid.iloc[-1]:
        raise ValueError("所选日期缺少有效行情，请先更新数据")
    fields = [*_BASE_FIELDS, *(item.spec for item in requested), *_swing_display_fields(query)]
    metrics, exact = calculate_metrics(frame, fields, reference_prices, swing_reversal_pct=query.swing_reversal_pct, swing_points=[point])
    row = _row(symbol, names[symbol], _industries().get(symbol), frame, metrics, exact)
    bars = [TrendEvidenceBar(
        date=day, **{key: _number(value[key]) for key in ("open", "high", "low", "close", "volume")},
        change_pct=_number(metrics.at[day, "change_pct"]), body_pct=_number(metrics.at[day, "body_pct"]),
    ) for day, value in frame.iterrows()]
    warnings = ["图证读取当前本地缓存；如需保留当次证据，请显式创建历史研究。"]
    if query.reference and query.reference.as_of > point:
        warnings.append("固定形态参照晚于所选日期；此图仅用于事后形态核对。")
    return TrendSearchEvidence(
        query=query, as_of=point, row=row, bars=bars, reference_bars=reference_bars, reference_source=reference_source,
        conditions=_checks_at(query.conditions, metrics, exact, [point])[point], warnings=warnings,
        swings=swing_evidence(frame, query.conditions, query.swing_reversal_pct),
    )


class SaveTrendSearchRequest(StudyModel):
    title: str = Field(min_length=1, max_length=120)
    query: TrendSearchQuery

    @model_validator(mode="after")
    def validate_title(self) -> SaveTrendSearchRequest:
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("筛选名称不能为空")
        return self


class SavedTrendSearch(SaveTrendSearchRequest):
    id: str


def list_saved_trends() -> list[SavedTrendSearch]:
    from kan.storage import workspace_db

    payload = workspace_db.get_state("trend_search:saved") or {"items": []}
    return [SavedTrendSearch.model_validate(item) for item in cast(list[dict], payload["items"])]


def save_trend_search(title: str, query: TrendSearchQuery) -> SavedTrendSearch:
    """仅保存命名条件，不读取行情、不运行或创建研究。"""
    from kan.storage import workspace_db

    saved = SavedTrendSearch(id=uuid4().hex, title=title, query=query)
    with workspace_db.transaction() as conn:
        payload = workspace_db.get_state("trend_search:saved", conn=conn) or {"items": []}
        workspace_db.put_state("trend_search:saved", {"items": [saved.model_dump(mode="json"), *cast(list[dict], payload["items"])]}, conn=conn)
    return saved


def delete_saved_trend(saved_id: str) -> bool:
    from kan.storage import workspace_db

    with workspace_db.transaction() as conn:
        payload = workspace_db.get_state("trend_search:saved", conn=conn) or {"items": []}
        remaining = [item for item in cast(list[dict], payload["items"]) if item["id"] != saved_id]
        if len(remaining) == len(cast(list[dict], payload["items"])):
            return False
        workspace_db.put_state("trend_search:saved", {"items": remaining}, conn=conn)
    return True
