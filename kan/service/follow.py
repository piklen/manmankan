"""固定已保存的名单和事件日，仅核对之后的行情。"""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from kan.core.event_paths import PathOptions, PricePath, PricePathSummary
from kan.domain.market_study import StudyModel
from kan.domain.programs import (
    BenchmarkCode,
    FrozenScope,
    ProgramAnalysis,
    ProgramCoverage,
    ProgramDay,
    ProgramRow,
    ResearchProgram,
)
from kan.service import market_study as study
from kan.service import programs
from kan.service.experiments import ExperimentResult, ExperimentSummary, summarize_experiment
from kan.service.trend_search import TrendSearchCoverage, TrendSearchResult
from kan.service.trend_summary import TrendSummary, recheck_query

_Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]
DayChange = Literal["matched", "entered", "continued", "exited"]


# 旧程序输出的路径字段与当前版本不同。只核对原范围、截止日、覆盖与命中明细。
class _Comparison(BaseModel):
    name: str
    coverage: ProgramCoverage
    matched_codes: list[_Code]
    overlap: int


class _Analysis(BaseModel):
    comparisons: list[_Comparison]


class _ProgramSnapshot(StudyModel):
    as_of: date
    first_date: date
    coverage: ProgramCoverage
    summaries: list[dict[str, Any]]
    warnings: list[str]
    analysis: _Analysis | None = None
    execution: list[dict[str, Any]] = Field(default_factory=list)
    sweep: dict[str, Any] | None = None


class _SavedSummary(_ProgramSnapshot):
    matched_codes: list[_Code]


class _CurrentMatch(BaseModel):
    symbol: _Code
    date: date
    values: dict[str, float | bool | None] = Field(default_factory=dict)


class _AnalysisRequest(BaseModel):
    compare: list[str] = Field(default_factory=list)
    timeline: bool = False


class _OriginalScope(BaseModel):
    universe: Literal["all", "personal", "codes"]
    codes: list[_Code]
    as_of: date | None
    event: str
    analysis: _AnalysisRequest | None = None
    frozen_scope: FrozenScope | None = None
    historical_scope: dict[str, Any] | None = None
    lookback_days: int = 252


class _SavedResult(_ProgramSnapshot):
    engine_version: str | None = None
    current: list[_CurrentMatch]
    program: _OriginalScope
    scope_codes: list[_Code]
    chip_observations: list[dict[str, Any]] = Field(default_factory=list)
    market: list[dict[str, Any]] = Field(default_factory=list)
    scope_daily: dict[str, int] = Field(default_factory=dict)
    events: list[dict[str, Any]]
    truncated: bool
    matched_codes: list[_Code] | None = None


class _TimelineAnalysis(_Analysis):
    timeline: list[ProgramDay] = Field(min_length=1, max_length=1260)


class _TimelineResult(_SavedResult):
    analysis: _TimelineAnalysis


_SavedQuery = TrendSummary | TrendSearchResult | _SavedSummary | _SavedResult | ExperimentResult | ExperimentSummary
_INCONSISTENT = "结果的名单明细与日期、范围或数量不一致，请重新导出"


def _validate_codes(
    codes: list[str], coverage: TrendSearchCoverage | ProgramCoverage, total: int, scope: set[str] | None,
) -> set[str]:
    unique = set(codes)
    if (coverage.total != total or len(codes) != len(unique) or len(codes) != coverage.matched
            or coverage.matched > coverage.evaluated or coverage.missing < 0
            or coverage.total != coverage.evaluated + coverage.missing
            or any(not re.fullmatch("[0-9]{6}", code) for code in codes)
            or (scope is not None and not unique.issubset(scope))):
        raise ValueError(_INCONSISTENT)
    return unique


def _check_group(names: list[str], group: str) -> None:
    if len(set(names)) != len(names) or any(not name or name != name.strip() for name in names):
        raise ValueError("结果中的组名为空或重复，请重新导出")
    if group not in names:
        raise ValueError("未找到 --from-group 指定的组，请核对原结果中的组名")


def _program_codes(previous: _SavedResult | _SavedSummary, group: str | None) -> list[str]:
    total = previous.coverage.total
    scope = None
    if isinstance(previous, _SavedResult):
        codes = [row.symbol for row in previous.current]
        scope = set(previous.scope_codes)
        program = previous.program
        if (
            ("matched_codes" in previous.model_fields_set and previous.matched_codes != codes)
            or len(scope) != len(previous.scope_codes) or len(scope) != total
            or (previous.scope_daily and previous.scope_daily.get(previous.as_of.isoformat()) != total)
            or (program.frozen_scope is not None and (
                scope != set(program.frozen_scope.members) or program.frozen_scope.excluded_st != previous.coverage.excluded_st
            ))
            or (program.universe == "codes" and not scope.issubset(program.codes))
            or (program.as_of is not None and program.as_of != previous.as_of)
            or any(row.date != previous.as_of for row in previous.current)
        ):
            raise ValueError(_INCONSISTENT)
    else:
        codes = previous.matched_codes
    main = _validate_codes(codes, previous.coverage, total, scope)
    if previous.first_date > previous.as_of:
        raise ValueError(_INCONSISTENT)
    if group is None:
        return codes

    # 对照组独立于主事件。主事件没命中时仍可继续追踪有命中的对照组。
    comparisons = previous.analysis.comparisons if previous.analysis else []
    names = [item.name for item in comparisons]
    _check_group(names, group)
    if isinstance(previous, _SavedResult):
        requested = previous.program.analysis
        if not requested or requested.compare != names:
            raise ValueError(_INCONSISTENT)
    for item in comparisons:
        members = _validate_codes(item.matched_codes, item.coverage, total, scope)
        if (item.overlap != len(main & members) or len(main | members) > total
                or item.coverage.excluded_st != previous.coverage.excluded_st):
            raise ValueError(_INCONSISTENT)
        if isinstance(previous, _SavedResult) and any(
            (row.values.get(item.name) is True) != (row.symbol in members) for row in previous.current
        ):
            raise ValueError(_INCONSISTENT)
    return comparisons[names.index(group)].matched_codes


def _experiment_codes(previous: ExperimentResult | ExperimentSummary, group: str | None) -> list[str]:
    if group is None:
        raise ValueError("experiment 结果必须用 --from-group 指定条件组名称")
    names = [item.name for item in previous.variants]
    _check_group(names, group)
    if previous.compared_at is not None and previous.compared_at >= previous.as_of:
        raise ValueError(_INCONSISTENT)
    scope = None
    if isinstance(previous, ExperimentResult):
        query = previous.query
        scope = set(previous.scope_codes)
        if (
            (query.as_of is not None and query.as_of != previous.as_of)
            or len(scope) != len(previous.scope_codes)
            or (query.universe == "codes" and not scope.issubset(query.codes))
            or names != [item.name for item in query.variants]
            or len({row.symbol for row in previous.rows}) != len(previous.rows)
        ):
            raise ValueError(_INCONSISTENT)
        missing = dict.fromkeys(names, 0)
        for row in previous.rows:
            if row.symbol not in scope or [outcome.name for outcome in row.outcomes] != names:
                raise ValueError(_INCONSISTENT)
            for outcome in row.outcomes:
                snapshot = outcome.current
                missing[outcome.name] += snapshot.matched is None
                if (snapshot.matched is True) != (
                    bool(snapshot.conditions) and all(check.matched is True for check in snapshot.conditions)
                ):
                    raise ValueError(_INCONSISTENT)
        if any(item.coverage.missing != missing[item.name] for item in previous.variants):
            raise ValueError(_INCONSISTENT)
        # 完整明细还含未知、差一项和退出的成员，只认各组 current.matched。
        summary = summarize_experiment(previous)
    else:
        summary = previous
    groups: dict[str, list[str]] = {}
    memberships = []
    for variant in summary.variants:
        if variant.matched_codes is None:
            raise ValueError("计数结果没有组内命中名单，请改用完整 JSON 或 --summary")
        if variant.coverage.excluded_st != summary.excluded_st:
            raise ValueError(_INCONSISTENT)
        groups[variant.name] = variant.matched_codes
        memberships.append(_validate_codes(variant.matched_codes, variant.coverage, summary.scope_count, scope))
    union, intersection = set.union(*memberships), set.intersection(*memberships)
    if (len(union) != summary.union_count or len(intersection) != summary.intersection_count
            or len(union) > summary.scope_count):
        raise ValueError(_INCONSISTENT)
    if isinstance(previous, ExperimentResult) and (
        union != set(previous.union_codes) or intersection != set(previous.intersection_codes)
    ):
        raise ValueError(_INCONSISTENT)
    return groups[group]


def _check_day_codes(row: ProgramDay, allowed: set[str] | None) -> None:
    """七种变化互斥。没有上一交易日时仅能给出当日基准名单。"""
    counts = row.changes
    seen: set[str] = set()
    for name, members in row.codes:
        if name == "baseline":
            expected = 0 if counts else row.matched
        else:
            expected = getattr(counts, name) if counts else 0
        before = len(seen)
        seen.update(members)
        if len(members) != expected or len(seen) != before + expected:
            raise ValueError(_INCONSISTENT)
    if ((allowed is not None and not seen <= allowed)
            or any(len(code) != 6 or not code.isascii() or not code.isdigit() for code in seen)):
        raise ValueError(_INCONSISTENT)


def _timeline_codes(previous: _TimelineResult, day: date, change: str) -> list[str]:
    """只信任能逐日对上前后名单、范围和截止日明细的完整结果。"""
    program = previous.program
    rows = previous.analysis.timeline
    if not program.analysis or not program.analysis.timeline:
        raise ValueError("请在研究程序中启用逐日变化并导出完整结果")
    current = _program_codes(previous, None)
    scope = set(previous.scope_codes)
    historical = program.historical_scope is not None
    # 历史名册可以含截止日已退出范围的股票，不能仅按截止日名单校验。
    allowed = set(program.codes) if program.universe == "codes" else None
    if not historical:
        allowed = scope
    if (len(rows) > program.lookback_days or rows[-1].date != previous.as_of
            or (rows[0].previous_date is not None and len(rows) < program.lookback_days)
            or historical != bool(previous.scope_daily)
            or (historical and len(previous.scope_daily) != len(rows))):
        raise ValueError(_INCONSISTENT)

    selected = None
    prior: ProgramDay | None = None
    matches: set[str] = set()
    for row in rows:
        counts, codes = row.changes, row.codes
        total = previous.scope_daily.get(row.date.isoformat()) if historical else len(scope)
        if (row.total != total or not 0 <= row.matched <= row.evaluated <= row.total
                or row.evaluated + row.missing != row.total
                or not 0 <= row.events <= (row.matched if row.eligible else 0)
                or (row.previous_date is None) != (counts is None)
                or (row.previous_date is not None and row.previous_date >= row.date)
                or (prior is not None and row.previous_date != prior.date)):
            raise ValueError(_INCONSISTENT)
        _check_day_codes(row, allowed)
        if counts and (
            (not historical and (counts.joined or counts.left))
            or counts.current_unknown > row.missing
            or counts.entered + counts.continued + counts.exited > counts.comparable
            or counts.comparable + counts.previous_unknown + counts.joined > row.evaluated
            or (prior is not None and (
                counts.previous_unknown > prior.missing
                or counts.comparable + counts.current_unknown + counts.left > prior.evaluated
                or matches != {*codes.continued, *codes.exited, *codes.current_unknown, *codes.left}
            ))
        ):
            raise ValueError(_INCONSISTENT)
        matches = set(row.matched_codes())
        if len(matches) != row.matched:
            raise ValueError(_INCONSISTENT)
        if row.date == day:
            selected = row
        prior = row
    coverage = previous.coverage
    eligible = [r for r in rows if r.eligible]
    if (matches != set(current) or rows[-1].evaluated != coverage.evaluated
            or not eligible or eligible[0].date != previous.first_date
            or sum(r.total for r in eligible) != coverage.historical_total
            or sum(r.evaluated for r in eligible) != coverage.historical_evaluated
            or sum(r.matched for r in eligible) != coverage.historical_matched
            or sum(r.events for r in eligible) != coverage.events):
        raise ValueError(_INCONSISTENT)
    if selected is None:
        raise ValueError("--from-day 不在原结果的逐日变化中，请核对交易日")
    if change == "matched":
        return selected.matched_codes()
    if selected.changes is None:
        raise ValueError("所选日期没有前一交易日，无法核对变化，请选择 matched")
    return getattr(selected.codes, change)


def source_matches(
    raw: bytes, *, group: str | None = None, from_day: date | None = None, from_change: str | None = None,
) -> tuple[date, list[str]]:
    """只消费完整或精简结果。裸名单、计数、空名单和不一致的范围均不可用于追踪。"""
    if from_change is not None and from_day is None:
        raise ValueError("--from-change 需要配合 --from-day")
    if from_day is not None:
        if group is not None:
            raise ValueError("--from-day 不能与 --from-group 同用")
        if from_change is not None and from_change not in get_args(DayChange):
            raise ValueError("--from-change 请选择 matched、entered、continued 或 exited")
        try:
            result = _TimelineResult.model_validate_json(raw.decode("utf-8-sig"), strict=True)
        except (ValueError, RecursionError):
            raise ValueError("--from-day 需要启用逐日变化的 program 完整结果，不能使用精简输出") from None
        codes = _timeline_codes(result, from_day, from_change or "matched")
        if not codes:
            raise ValueError("所选日期和分组的名单为空，无法追踪")
        return from_day, codes
    if group is not None:
        group = group.strip()
        if not group:
            raise ValueError("--from-group 需要非空组名")
    try:
        previous: _SavedQuery = TypeAdapter(_SavedQuery).validate_json(raw.decode("utf-8-sig"), strict=True)
    except (ValueError, RecursionError):
        raise ValueError("需要 kan trend、program 或 experiment 的完整 JSON 或 --summary 输出") from None

    if isinstance(previous, TrendSummary | TrendSearchResult):
        if group is not None:
            raise ValueError("trend 结果没有对照组，请移除 --from-group")
        codes = recheck_query(previous).codes
    elif isinstance(previous, ExperimentResult | ExperimentSummary):
        codes = _experiment_codes(previous, group)
    else:
        codes = _program_codes(previous, group)
    if not codes:
        raise ValueError("选定范围没有命中股票，无法使用空名单")
    return previous.as_of, codes


class _FollowOptions(PathOptions):
    model_config = ConfigDict(hide_input_in_errors=True)
    event_date: date = Field(description="原结果截止日或选定的逐日变化日期，按这一天的收盘核对之后的变化")
    benchmark: BenchmarkCode | None = None
    windows: list[Annotated[int, Field(strict=True, ge=1, le=120)]] = Field(
        default_factory=lambda: [1, 3, 5, 10, 20], min_length=1, max_length=8,
        description="观察窗口，默认 1、3、5、10、20 个交易日",
    )


class FollowRequest(_FollowOptions):
    codes: list[_Code] = Field(min_length=1, max_length=10_000, description="原结果选定名单中的六位代码")
    as_of: date | None = Field(default=None, description="观察截止日，默认最近已收盘交易日")

    @model_validator(mode="after")
    def check_scope(self) -> FollowRequest:
        if len(set(self.codes)) != len(self.codes):
            raise ValueError("原名单代码不能重复")
        if self.as_of is not None and self.as_of < self.event_date:
            raise ValueError("观察截止日不能早于原结果的事件日")
        return self


class FollowCoverage(StudyModel):
    total: int
    evaluated: int = Field(description="本次有有效事件日收盘的原名单成员数，各窗口另计完整样本")
    missing: int


class FollowRow(StudyModel):
    symbol: str
    name: str | None
    industry: str | None
    close: float | None = Field(description="本次读取的事件日收盘")
    paths: list[PricePath]
    reason: str | None = None


class FollowStats(_FollowOptions):
    as_of: date
    coverage: FollowCoverage
    summaries: list[PricePathSummary]
    warnings: list[str]


class FollowSummary(FollowStats):
    codes: list[str]


class FollowResult(FollowSummary):
    rows: list[FollowRow]


def run_follow(request: FollowRequest, *, sync: bool = False) -> FollowResult:
    """按原日期指定唯一入样日。事件日价格缺失的股票保留在名单内，不能换一天入样。"""
    calendar, cutoff = study.resolve_market_calendar(request.as_of, cache_only=not sync)
    if request.event_date not in calendar or request.event_date > cutoff:
        raise ValueError("原结果的事件日必须为不晚于观察截止日的市场交易日")
    days = calendar.index(cutoff) - calendar.index(request.event_date) + 1
    if days > 252:
        raise ValueError("从事件日到观察截止日最多 252 个交易日，请指定更早的 --as-of")
    program = ResearchProgram(
        universe="codes", codes=request.codes, as_of=cutoff, event="close > 0", sample_policy="every",
        analysis=ProgramAnalysis(sample_dates=[request.event_date]), lookback_days=days,
        paths=PathOptions(**request.model_dump(include=set(PathOptions.model_fields))),
        benchmark=request.benchmark,
    )
    rows: dict[str, FollowRow] = {}

    def collect(event: ProgramRow) -> None:
        if event.date != request.event_date or event.symbol in rows:
            raise ValueError("事件日或成员不一致，无法核对原名单")
        # 只投影行情字段。恒真条件的重现时间不代表原筛选条件再次成立。
        rows[event.symbol] = FollowRow(
            symbol=event.symbol, name=event.name, industry=event.industry, close=event.close,
            paths=[PricePath(**{key: getattr(path, key) for key in PricePath.model_fields})
                   for path in event.paths],
        )

    result = programs.run_program(program, sync=sync, on_event=collect)
    if len(rows) != result.coverage.events or not rows.keys() <= set(request.codes):
        raise ValueError("事件样本与原名单不一致，无法核对全部成员")
    total = len(request.codes)
    coverage = FollowCoverage(total=total, evaluated=len(rows), missing=total - len(rows))
    warnings = [
        "固定原名单和事件日，按本次读取的日线核对价格变化，不重新筛选或判断原条件重现。名称与行业取自当前目录。",
    ]
    if coverage.missing:
        warnings.append(f"原名单中 {coverage.missing} 只股票缺少事件日行情，不计入各窗口样本。")
    if request.benchmark and any(item.excess.count < item.complete for item in result.summaries):
        warnings.append("部分完整窗口缺少连续基准收盘，不计入同期超额变化。")
    if any(item.next_open.count < item.complete for item in result.summaries):
        warnings.append("部分完整窗口缺少次日开盘，不计入开盘相关统计。")
    return FollowResult(
        **request.model_dump(exclude={"as_of"}), as_of=cutoff, coverage=coverage, warnings=warnings,
        summaries=[PricePathSummary(**{key: getattr(item, key) for key in PricePathSummary.model_fields})
                   for item in result.summaries],
        rows=[rows[code] if code in rows else FollowRow(
            symbol=code, name=None, industry=None, close=None, paths=[], reason="事件日缺少有效行情",
        ) for code in request.codes],
    )


def follow_output(
    result: FollowResult, *, summary: bool = False, counts_only: bool = False,
) -> dict[str, Any]:
    if counts_only:
        return result.model_dump(mode="json", include=set(FollowStats.model_fields))
    if summary:
        return result.model_dump(mode="json", include=set(FollowSummary.model_fields))
    return result.model_dump(mode="json")
