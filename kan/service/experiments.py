"""用同一范围、行情和指标对照多组明确条件，不保存运行或研究。"""

from __future__ import annotations

from collections import Counter
from datetime import date

from pydantic import Field, model_validator

from kan.domain.market_study import StudyCheck, StudyCondition, StudyModel
from kan.service import trend_search as trend


class ExperimentVariant(StudyModel):
    name: str = Field(min_length=1, max_length=80)
    conditions: list[StudyCondition] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def validate_conditions(self) -> ExperimentVariant:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("请填写条件组名称")
        if any(item.field == "shape_distance" for item in self.conditions):
            raise ValueError("多组对照不支持形态距离，请在单组筛选中指定参照")
        return self


class ExperimentRequest(trend.TrendScope):
    variants: list[ExperimentVariant] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_names(self) -> ExperimentRequest:
        if len({group.name for group in self.variants}) != len(self.variants):
            raise ValueError("条件组名称不能重复")
        return self


class ExperimentVariantSummary(StudyModel):
    name: str
    coverage: trend.TrendSearchCoverage
    near_miss: int
    comparison: trend.TrendComparisonCoverage | None


class ExperimentOutcome(StudyModel):
    name: str
    current: trend.TrendComparisonSnapshot
    near_miss: bool
    previous: trend.TrendComparisonSnapshot | None
    status: trend.TrendChange | None


class ExperimentRow(StudyModel):
    symbol: str
    name: str
    industry: str | None
    outcomes: list[ExperimentOutcome]


class ExperimentResult(StudyModel):
    query: ExperimentRequest
    as_of: date
    compared_at: date | None
    scope_codes: list[str]
    excluded_st: int
    common_data_date: date | None
    common_data_count: int
    variants: list[ExperimentVariantSummary]
    union_codes: list[str]
    intersection_codes: list[str]
    rows: list[ExperimentRow]
    warnings: list[str]


def _outcome(
    summary: ExperimentVariantSummary,
    current: trend.TrendComparisonSnapshot,
    previous: trend.TrendComparisonSnapshot | None,
) -> ExperimentOutcome:
    # 逐项都可核对且仅一项未通过。单条件未命中或资料不足都不算差一项。
    near_miss = (
        current.matched is False
        and len(current.conditions) > 1
        and sum(check.matched is False for check in current.conditions) == 1
    )
    if current.matched is None:
        summary.coverage.missing += 1
    else:
        summary.coverage.evaluated += 1
        summary.coverage.matched += int(current.matched)
        summary.near_miss += int(near_miss)
    status = None
    if previous is not None and summary.comparison is not None:
        status = trend._record_change(summary.comparison, previous, current)
    return ExperimentOutcome(
        name=summary.name,
        current=current,
        previous=previous,
        status=status,
        near_miss=near_miss,
    )


def sync_experiment_history(request: ExperimentRequest) -> dict:
    """各组所需行情一起补齐，避免重复下载相同日期。"""
    return trend._sync_scope(request, [c for variant in request.variants for c in variant.conditions])


def run_experiment(request: ExperimentRequest) -> ExperimentResult:
    """合并各组需要的指标和交易日，只读一次每只股票的日线。"""
    sessions, as_of = trend.resolve_market_calendar(request.as_of)
    sessions = [day for day in sessions if day <= as_of]
    compared_at = trend._comparison_date(request, sessions, as_of)
    points = [as_of, compared_at] if compared_at else [as_of]
    members, industries, _, excluded_st = trend._trend_scope(request)
    codes = [symbol for symbol, _ in members]
    summaries = [
        ExperimentVariantSummary(
            name=variant.name,
            near_miss=0,
            coverage=trend.TrendSearchCoverage(
                total=len(codes),
                evaluated=0,
                matched=0,
                missing=0,
                excluded_st=excluded_st,
            ),
            comparison=trend.TrendComparisonCoverage() if compared_at else None,
        )
        for variant in request.variants
    ]

    # 指标按字段与窗口共享，判断另含比较符与阈值，保留各组原有的条件顺序。
    conditions: list[StudyCondition] = []
    indexes: list[list[int]] = []
    seen: dict[tuple[str, str, float], int] = {}
    for variant in request.variants:
        group = []
        for item in variant.conditions:
            key = (item.key, item.operator, item.value)
            if key not in seen:
                seen[key] = len(conditions)
                conditions.append(item)
            group.append(seen[key])
        indexes.append(group)
    fields = list(dict.fromkeys((item.field, item.window) for item in conditions))
    read = trend._trend_reader(codes, sessions, conditions, compared_at)
    cutoffs: Counter[date] = Counter()
    rows, union, intersection = [], [], []
    for symbol, name in members:
        try:
            frame = trend._read_trend_frame(read, symbol, name, request.exclude_st, cutoffs)
            available = [day for day in points if day in frame.index and frame.at[day, "valid"]]
            checks: dict[date, list[StudyCheck]] = {}
            if available:
                metrics, exact = trend.calculate_metrics(
                    frame,
                    fields,
                    swing_reversal_pct=request.swing_reversal_pct,
                    swing_points=available,
                )
                checks = trend._checks_at(conditions, metrics, exact, available)
            snapshots = {
                day: [
                    trend._snapshot(
                        frame, day, [checks[day][i] for i in group] if day in checks else []
                    )
                    for group in indexes
                ]
                for day in points
            }
        except (ValueError, OSError) as exc:
            missing = trend.TrendComparisonSnapshot(matched=None, reason=str(exc))
            snapshots = {day: [missing] * len(summaries) for day in points}

        outcomes = [
            _outcome(
                summary, snapshots[as_of][i], snapshots[compared_at][i] if compared_at else None
            )
            for i, summary in enumerate(summaries)
        ]
        if any(item.current.matched for item in outcomes):
            union.append(symbol)
        if all(item.current.matched for item in outcomes):
            intersection.append(symbol)
        if any(
            item.current.matched is not False
            or item.near_miss
            or item.status in {"exited", "uncertain"}
            for item in outcomes
        ):
            rows.append(
                ExperimentRow(
                    symbol=symbol,
                    name=name,
                    industry=industries.get(symbol),
                    outcomes=outcomes,
                )
            )

    warnings = [
        "各组使用同一范围和本机行业归属。组内全部条件通过才计入命中。",
        "明细保留命中、差一项、资料不足及跨日退出或无法比较的股票。差一项只计可完整核对的多条件组。",
        "历史数据不预示未来，条件对照不构成投资建议。",
    ]
    return ExperimentResult(
        query=request,
        as_of=as_of,
        compared_at=compared_at,
        scope_codes=codes,
        excluded_st=excluded_st,
        variants=summaries,
        rows=rows,
        union_codes=union,
        intersection_codes=intersection,
        warnings=warnings,
        common_data_date=max(cutoffs, key=lambda day: (cutoffs[day], day)) if cutoffs else None,
        common_data_count=max(cutoffs.values(), default=0),
    )


class ExperimentVariantMatches(ExperimentVariantSummary):
    matched_codes: list[str] | None = Field(
        default=None, exclude_if=lambda codes: codes is None,
        description="摘要列出本组全部命中代码。仅计数时省略该字段。",
    )


class ExperimentSummary(StudyModel):
    as_of: date
    compared_at: date | None
    scope_count: int
    excluded_st: int
    common_data_date: date | None
    common_data_count: int
    union_count: int
    intersection_count: int
    variants: list[ExperimentVariantMatches]
    warnings: list[str]


def summarize_experiment(result: ExperimentResult, *, counts_only: bool = False) -> ExperimentSummary:
    """复用本次结果的覆盖与交并集。只看计数时无需再次遍历明细、收集代码。"""
    matched: dict[str, list[str]] = {}
    if not counts_only:
        matched = {item.name: [] for item in result.variants}
        for row in result.rows:
            for outcome in row.outcomes:
                if outcome.current.matched:
                    matched[outcome.name].append(row.symbol)
    return ExperimentSummary(
        as_of=result.as_of,
        compared_at=result.compared_at,
        scope_count=len(result.scope_codes),
        excluded_st=result.excluded_st,
        common_data_date=result.common_data_date,
        common_data_count=result.common_data_count,
        union_count=len(result.union_codes),
        intersection_count=len(result.intersection_codes),
        variants=[
            ExperimentVariantMatches(**item.model_dump(), matched_codes=matched.get(item.name))
            for item in result.variants
        ],
        warnings=result.warnings,
    )
