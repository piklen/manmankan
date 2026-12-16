"""趋势筛选的精简视图。仅投影已计算结果，不重新筛选或读取行情。"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Literal

from pydantic import Field

from kan.domain.market_study import StudyModel
from kan.service.trend_search import (
    TrendComparisonCoverage,
    TrendSearchCoverage,
    TrendSearchQuery,
    TrendSearchResult,
    TrendSegment,
)


class TrendSummaryRow(StudyModel):
    symbol: str
    name: str
    industry: str | None
    close: float
    change_pct: float | None
    current_segment: TrendSegment | None
    values: dict[str, float | None]
    lower_bounds: list[str]


class TrendComparisonCounts(StudyModel):
    as_of: date
    coverage: TrendComparisonCoverage


class TrendSummaryComparison(TrendComparisonCounts):
    entered_codes: list[str]
    continued_codes: list[str]
    exited_codes: list[str]


ColumnStatus = Literal["no_matches", "all_missing", "partial", "complete"]


class TrendColumnCoverage(StudyModel):
    status: ColumnStatus
    available: int
    missing: int
    zero: int


class TrendCounts(StudyModel):
    as_of: date
    coverage: TrendSearchCoverage
    common_data_date: date | None
    common_data_count: int
    missing_reasons: dict[str, int]
    column_missing: dict[str, int]
    column_coverage: dict[str, TrendColumnCoverage] = Field(default_factory=dict)
    comparison: TrendComparisonCounts | None
    warnings: list[str]


class TrendSummary(TrendCounts):
    query: TrendSearchQuery
    matched_codes: list[str]
    rows: list[TrendSummaryRow]
    comparison: TrendSummaryComparison | None


def summarize_trends(result: TrendSearchResult, *, counts_only: bool = False) -> TrendSummary | TrendCounts:
    """保留全部命中及用户指定数值，资料不足与展示列缺失分别计数。"""
    query = result.query
    column_coverage = {}
    absent, partial = [], []
    for item in query.columns:
        key = item.key
        missing = sum(row.values[key] is None for row in result.rows)
        available = len(result.rows) - missing
        status: ColumnStatus
        if not result.rows:
            status = "no_matches"
        elif not available:
            status = "all_missing"
            absent.append(key)
        elif missing:
            status = "partial"
            partial.append(f"{key}（缺 {missing}/{len(result.rows)}）")
        else:
            status = "complete"
        column_coverage[key] = TrendColumnCoverage(
            status=status, available=available, missing=missing,
            zero=sum(row.values[key] == 0 for row in result.rows),
        )
    warnings = list(result.warnings)
    if any(item.current_segment and item.current_segment.bound == "at_least" for item in result.rows):
        warnings.append("连续段 at_least 表示天数下界，累计涨跌仅覆盖可见区间。")
    if result.missing_rows:
        warnings.append("精简结果按原因汇总资料缺口，逐股原因见完整结果的 missing_rows。")
    if absent:
        warnings.append(f"{'、'.join(absent)} 在全部 {len(result.rows)} 只命中股票中整列缺失，保留 null。可加 --sync 尝试补齐所需资料。")
    if partial:
        warnings.append(f"{'、'.join(partial)} 在命中股票中部分缺失，保留 null。")
    changes = result.comparison
    counts = TrendCounts(
        as_of=result.as_of, coverage=result.coverage,
        common_data_date=result.common_data_date, common_data_count=result.common_data_count,
        missing_reasons=dict(Counter(row.reason for row in result.missing_rows)),
        column_missing={key: stats.missing for key, stats in column_coverage.items()},
        column_coverage=column_coverage, warnings=warnings,
        comparison=TrendComparisonCounts(as_of=changes.as_of, coverage=changes.coverage) if changes else None,
    )
    if counts_only:
        return counts

    keys = dict.fromkeys(item.key for item in (*query.conditions, *query.columns))
    rows = []
    for row in result.rows:
        values = {key: row.values[key] for key in keys}
        rows.append(TrendSummaryRow(
            symbol=row.symbol, name=row.name, industry=row.industry,
            close=row.close, change_pct=row.change_pct, current_segment=row.current_segment,
            values=values, lower_bounds=[key for key in row.lower_bounds if key in keys],
        ))
    comparison = None
    if changes:
        comparison = TrendSummaryComparison(
            as_of=changes.as_of, coverage=changes.coverage,
            entered_codes=[item.symbol for item in changes.rows if item.status == "entered"],
            continued_codes=[item.symbol for item in changes.rows if item.status == "continued"],
            exited_codes=[item.symbol for item in changes.rows if item.status == "exited"],
        )
    return TrendSummary(
        **counts.model_dump(exclude={"comparison"}), query=query, comparison=comparison,
        matched_codes=[row.symbol for row in rows], rows=rows,
    )


def recheck_query(previous: TrendSummary | TrendSearchResult) -> TrendSearchQuery:
    """复筛固定已经命中的成员。界面预填原日期，命令行按本次明确的日期查询。"""
    codes = [row.symbol for row in previous.rows]
    unique = set(codes)
    coverage = previous.coverage
    if (
        (previous.query.as_of is not None and previous.query.as_of != previous.as_of)
        or coverage.matched != len(codes)
        or coverage.evaluated < len(codes)
        or coverage.missing < 0
        or coverage.total != coverage.evaluated + coverage.missing
        or len(codes) != len(unique)
        or any(not re.fullmatch("[0-9]{6}", code) for code in codes)
        or (previous.query.universe == "codes" and not unique.issubset(previous.query.codes))
        or (isinstance(previous, TrendSummary) and previous.matched_codes != codes)
        or (isinstance(previous, TrendSearchResult) and (
            not unique.issubset(previous.scope_codes)
            or len(set(previous.scope_codes)) != coverage.total
            or any(row.date != previous.as_of for row in previous.rows)
        ))
    ):
        raise ValueError("结果的命中明细与范围或数量不一致，请重新导出")
    if not codes:
        raise ValueError("前次结果没有命中股票，无法在该范围内复筛")
    return TrendSearchQuery(universe="codes", codes=codes, as_of=previous.as_of)
