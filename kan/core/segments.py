"""按交易日观察自定义分组。只读同一次程序求值的行情、成员和条件。"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date
from itertools import combinations
from statistics import fmean
from typing import TYPE_CHECKING

import numpy as np

from kan.core.factor_study import _corr
from kan.core.returns import rolling_returns
from kan.core.swings import price_relation
from kan.domain.segments import (
    SegmentDay,
    SegmentDefinition,
    SegmentLink,
    SegmentOptions,
    SegmentOverlap,
    SegmentReport,
    SegmentStats,
    SegmentSummary,
)

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel


def _changes(panel: ProgramPanel, days: int, window: int) -> np.ndarray:
    """只取研究期及其预热段，在日截面上按当时成员归组。"""
    close = (panel.path_prices or panel.values)["close"][:, -days - window:]
    valid = np.isfinite(panel.values["close"][:, -days - window:]) & np.isfinite(close) & (close > 0)
    changes = np.empty((days, len(panel.members)))
    for i, prices in enumerate(close):
        changes[:, i] = rolling_returns(prices, valid[i], window)[-days:]
    return changes


def _membership(
    group: SegmentDefinition, panel: ProgramPanel, days: list[date], active: np.ndarray, by_code: dict[str, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """返回逐日已知成员、归属未知者，以及自带名册中不在当日研究范围的数量。"""
    n = len(days)
    if group.rule is not None:
        values = panel.values[group.rule][:, -n:].T
        return (values == 1) & active, ~np.isfinite(values) & active, np.zeros(n, dtype=int)
    included = np.zeros_like(active)
    counts = np.zeros(n + 1, dtype=int)
    for record in group.members or ():
        start = bisect_left(days, record.start)
        stop = bisect_right(days, record.end) if record.end else n
        if start >= stop:
            continue
        counts[start] += 1
        counts[stop] -= 1
        if record.code in by_code:
            included[start:stop, by_code[record.code]] = True
    included &= active
    return included, np.zeros_like(active), np.cumsum(counts[:-1]) - included.sum(axis=1)


def _statistics(
    members: np.ndarray, returns: np.ndarray, matches: np.ndarray, baseline: list[SegmentStats] | None = None,
    unknown: np.ndarray | None = None, outside: np.ndarray | None = None,
) -> list[SegmentStats]:
    complete = members & np.isfinite(returns)
    positive = complete & (returns > 0)
    evaluated = (members & np.isfinite(matches)).sum(axis=1)
    matched = (members & (matches == 1)).sum(axis=1)
    rows = []
    for j in range(len(members)):
        gains = returns[j, positive[j]]
        values = returns[j, complete[j]]
        median = float(np.median(values)) if len(values) else None
        scope = baseline[j].median_return_pct if baseline else None
        relative = None
        if scope is not None and median is not None:
            relative = median - scope if price_relation(median, scope) else 0.0
        count = became = ceased = 0
        if j:
            paired = complete[j] & complete[j - 1]
            count = int(paired.sum())
            became = int((paired & positive[j] & ~positive[j - 1]).sum())
            ceased = int((paired & positive[j - 1] & ~positive[j]).sum())
        rows.append(SegmentStats(
            total=int(members[j].sum()), unknown=int(unknown[j].sum()) if unknown is not None else 0,
            outside=int(outside[j]) if outside is not None else 0,
            evaluated=int(evaluated[j]), matched=int(matched[j]),
            available=len(values), positive=len(gains), positive_pct=len(gains) * 100 / len(values) if len(values) else None,
            median_return_pct=median, relative_pp=relative,
            max_gain_share_pct=float(gains.max() / gains.sum() * 100) if len(gains) else None,
            paired=count, became_positive=became, ceased_positive=ceased,
            breadth_delta_pp=(became - ceased) * 100 / count if count else None,
        ))
    return rows


def _market(panel: ProgramPanel, names: list[str], days: list[date]) -> list[dict[str, float | None]]:
    """按交易日读取独立市场截面，股票池为空或全体停牌也不能掩掉市场环境。"""
    by_date = {row.date: row.values for row in panel.market_context}
    return [{key: by_date.get(day, {}).get(key) for key in names} for day in days]


def _link(
    key: str, rows: list[SegmentStats], market: list[dict[str, float | None]],
) -> SegmentLink:
    data = [
        (context[key], row.relative_pp, row.positive_pct)
        for row, context in zip(rows, market, strict=True)
        if context[key] is not None and row.relative_pp is not None and row.positive_pct is not None
    ]
    strength = breadth = None
    if len(data) >= 3:
        x, relative, positive = np.asarray(data, dtype=float).T
        strength, breadth = _corr(x, relative), _corr(x, positive)
    return SegmentLink(field=key, days=len(data), relative_correlation=strength, breadth_correlation=breadth)


def _overlaps(cutoff: dict[str, tuple[np.ndarray, np.ndarray]]) -> list[SegmentOverlap]:
    pairs = []
    for left, right in combinations(cutoff, 2):
        a, known_a = cutoff[left]
        b, known_b = cutoff[right]
        known = known_a & known_b
        union = int(((a | b) & known).sum())
        intersection = int((a & b).sum())
        pairs.append(SegmentOverlap(
            left=left, right=right, known=int(known.sum()), intersection=intersection, union=union,
            overlap_pct=intersection * 100 / union if union else None,
        ))
    return pairs


def study_segments(panel: ProgramPanel, matches: np.ndarray, opts: SegmentOptions) -> SegmentReport:
    """分组与主事件独立。报告包含非入样日，每日统计先与当天实际范围取交集。"""
    days = panel.points[-panel.program.lookback_days:]
    size = len(days)
    returns = _changes(panel, size, opts.window)
    flags = matches[:, -size:].T
    active = panel.active[:, -size:].T if panel.active is not None else np.ones(flags.shape, dtype=bool)
    scope = _statistics(active, returns, flags)
    market = _market(panel, opts.market, days)
    by_code = {code: i for i, (code, _) in enumerate(panel.members)}
    daily = [
        SegmentDay(date=day, eligible=bool(panel.eligible[j - size]), scope=scope[j], market=market[j], groups={})
        for j, day in enumerate(days)
    ] if opts.daily else []
    groups = []
    cutoff = {}
    for name, group in opts.groups.items():
        included, unknown, outside = _membership(group, panel, days, active, by_code)
        rows = _statistics(included, returns, flags, scope, unknown, outside)
        for j, day_row in enumerate(daily):
            day_row.groups[name] = rows[j]
        if opts.overlaps:
            cutoff[name] = (included[-1].copy(), active[-1] & ~unknown[-1])
        differences = [row.relative_pp for row in rows if row.relative_pp is not None]
        positive = [row.positive_pct for row in rows if row.positive_pct is not None]
        groups.append(SegmentSummary(
            name=name, source=group.source or "program.rules", rule=group.rule,
            expression=panel.program.rules[group.rule] if group.rule else None,
            latest=rows[-1], valid_days=len(differences), stronger_days=sum(x > 0 for x in differences),
            mean_relative_pp=fmean(differences) if differences else None,
            mean_positive_pct=fmean(positive) if positive else None,
            links=[_link(key, rows, market) for key in opts.market],
        ))
    notes = [
        "按回看期全部交易日对照，主条件命中数独立于历史取样。组间可重叠，各组数量不能相加作为总数。",
        "相对变化以当天原范围中位数为基准。扩散变化对比相邻交易日的同组完整成员，窗口大于一天时两期有重叠。",
    ]
    if opts.market:
        notes.append("市场变量按同日配对。相关系数至少需三个有效交易日且序列有变化，仅描述同时变化。")
    return SegmentReport(
        as_of=days[-1], first_date=days[0], days=size, window=opts.window,
        basis="historical" if panel.history else "frozen" if panel.program.frozen_scope else "current",
        scope=scope[-1], market=market[-1], groups=groups, overlaps=_overlaps(cutoff), daily=daily, notes=notes,
    )
