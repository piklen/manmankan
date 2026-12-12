"""固定原池、分组和事件日。单股路径在同一批的不同对照中复用。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from itertools import combinations
from math import fsum
from statistics import fmean, median

import pandas as pd

from kan.core.event_paths import PathOptions, event_path
from kan.core.swings import price_relation
from kan.domain.cohorts import (
    CohortBatchResult,
    CohortCoverage,
    CohortDay,
    CohortDayWindow,
    CohortDifference,
    CohortEqualWeight,
    CohortGroupDay,
    CohortGroupWindow,
    CohortMember,
    CohortOverlap,
    CohortPath,
    CohortResult,
    CohortSample,
    CohortWindow,
)


def member_outcome(frame: pd.DataFrame | None, day: date, options: PathOptions) -> CohortMember:
    """事件日也可能没有行情。保留原成员，每个窗口分别记为缺失。"""
    if frame is None or day not in frame.index or not frame.at[day, "valid"]:
        return CohortMember(close=None, paths=[
            CohortPath(window=w, status="missing", missing_date=day) for w in options.windows
        ])
    paths = event_path(frame, int(frame.index.get_loc(day)), options, [None] * len(frame))
    return CohortMember(
        close=float(frame.at[day, "close"]),
        paths=[CohortPath(
            window=p.window, status=p.status, end_date=p.end_date, missing_date=p.missing_date,
            return_pct=p.return_pct, max_drawdown_pct=p.max_drawdown_pct,
        ) for p in paths],
    )


def _sample(paths: Iterable[CohortPath]) -> CohortSample:
    pending = missing = 0
    values = []
    for path in paths:
        if path.status == "pending":
            pending += 1
        elif path.status == "missing":
            missing += 1
        else:
            assert path.return_pct is not None
            values.append(path.return_pct)
    n = len(values)
    positive = sum(value > 0 for value in values)
    return CohortSample(
        total=n + pending + missing, complete=n, pending=pending, missing=missing,
        positive=positive, positive_ratio_pct=100 * positive / n if n else None,
        mean_return_pct=fmean(values) if n else None,
    )


def _merge(rows: Sequence[CohortSample]) -> CohortSample:
    """先合并股票日。跨日均值按各日完整成员数加权，与日期等权统计分开。"""
    count = sum(row.complete for row in rows)
    positive = sum(row.positive for row in rows)
    total = fsum(row.mean_return_pct * row.complete for row in rows if row.mean_return_pct is not None)
    return CohortSample(
        total=sum(row.total for row in rows), complete=count,
        missing=sum(row.missing for row in rows), pending=sum(row.pending for row in rows),
        positive=positive, positive_ratio_pct=100 * positive / count if count else None,
        mean_return_pct=total / count if count else None,
    )


def _difference(group: CohortSample, other: CohortSample) -> float | None:
    left, right = group.mean_return_pct, other.mean_return_pct
    if left is None or right is None:
        return None
    return left - right if price_relation(left, right) else 0.0


def _day(batch: CohortBatchResult, windows: list[int]) -> CohortDay:
    pool = []
    groups: dict[str, list[CohortGroupDay]] = {name: [] for name in batch.groups}
    memberships = {name: set(group.codes) for name, group in batch.groups.items()}
    for i, window in enumerate(windows):
        paths = {code: member.paths[i] for code, member in batch.outcomes.items()}
        whole = _sample(paths.values())
        pool.append(CohortDayWindow(window=window, **whole.model_dump()))
        for name, codes in memberships.items():
            selected = _sample(paths[code] for code in codes)
            remainder = _sample(path for code, path in paths.items() if code not in codes)
            groups[name].append(CohortGroupDay(
                window=window, **selected.model_dump(), remainder=remainder,
                vs_pool_pp=_difference(selected, whole), vs_remainder_pp=_difference(selected, remainder),
            ))
    return CohortDay(date=batch.date, pool=pool, groups=groups)


def _positive(values: list[float]) -> float | None:
    return sum(v > 0 for v in values) * 100 / len(values) if values else None


def _window(rows: Sequence[CohortDayWindow]) -> CohortWindow:
    values = [r.mean_return_pct for r in rows if r.mean_return_pct is not None]
    full = [r.mean_return_pct for r in rows if r.mean_return_pct is not None and r.complete == r.total]
    return CohortWindow(
        window=rows[0].window, dates=len(rows), **_merge(rows).model_dump(),
        equal_weight=CohortEqualWeight(
            days=len(values), mean_pct=fmean(values) if values else None,
            median_pct=median(values) if values else None, positive_ratio_pct=_positive(values),
            full_days=len(full), full_mean_pct=fmean(full) if full else None,
        ),
    )


def _paired(values: Iterable[float | None]) -> CohortDifference:
    deltas = [v for v in values if v is not None]
    return CohortDifference(
        days=len(deltas), mean_pp=fmean(deltas) if deltas else None, positive_ratio_pct=_positive(deltas),
    )


def _group_window(rows: list[CohortGroupDay]) -> CohortGroupWindow:
    return CohortGroupWindow(
        **_window(rows).model_dump(), remainder=_merge([row.remainder for row in rows]),
        vs_pool=_paired(row.vs_pool_pp for row in rows),
        vs_remainder=_paired(row.vs_remainder_pp for row in rows),
    )


def summarize_cohorts(batches: list[CohortBatchResult], windows: list[int], cutoff: date) -> CohortResult:
    daily = [_day(batch, windows) for batch in batches]
    pairs: dict[tuple[str, str], CohortOverlap] = {}
    observations = overlapping = ungrouped = missing = 0
    symbols: set[str] = set()
    by_name: dict[str, list[list[CohortGroupDay]]] = {}
    for batch, day in zip(batches, daily, strict=True):
        for name, data in day.groups.items():
            by_name.setdefault(name, []).append(data)
        symbols.update(batch.pool)
        observations += len(batch.pool)
        missing += sum(member.close is None for member in batch.outcomes.values())
        memberships = {name: set(g.codes) for name, g in batch.groups.items()}
        counts = Counter(code for group in memberships.values() for code in group)
        ungrouped += len(batch.pool) - len(counts)
        overlapping += sum(n > 1 for n in counts.values())
        # 组的输入顺序可逐批变化，同一对只汇总两组同时有声明的那些日期。
        for a, b in combinations(sorted(memberships), 2):
            if (a, b) not in pairs:
                pairs[a, b] = CohortOverlap(left=a, right=b, dates=0, left_total=0, right_total=0, shared=0)
            pair = pairs[a, b]
            pair.dates += 1
            pair.left_total += len(memberships[a])
            pair.right_total += len(memberships[b])
            pair.shared += len(memberships[a] & memberships[b])

    notes = [
        "固定每个事件日的原池和分组。按当日复权收盘观察，不重选或替换缺行情的成员，理由和反证不参与计算。",
        "组间可有重叠。余组指同日原池去掉本组。差值仅比较同日两侧均有完整记录的样本，按日期等权。",
        "仅汇总历史变化，不含成交费用和资金占用。同一股票及观察窗口可能重复，样本并非相互独立，不构成投资建议。",
    ]
    if missing:
        notes.append(f"有 {missing} 个股票日缺少事件日行情，各窗口均计为缺失。")
    return CohortResult(
        as_of=cutoff, windows=windows, warnings=notes, daily=daily, batches=batches,
        coverage=CohortCoverage(
            dates=len(batches), observations=observations, symbols=len(symbols),
            ungrouped=ungrouped, overlapping=overlapping, missing_start=missing,
        ),
        pool=[_window(rows) for rows in zip(*(day.pool for day in daily), strict=True)],
        groups={
            name: [_group_window(list(rows)) for rows in zip(*days, strict=True)]
            for name, days in by_name.items()
        },
        overlaps=list(pairs.values()),
    )
