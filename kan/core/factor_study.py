"""在同一主事件样本上检验数值因子。先确定当天分组，再读取各期后续变化。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from statistics import fmean, stdev
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from kan.core.event_samples import select_events
from kan.core.swings import RELATIVE_TOLERANCE, price_relation
from kan.domain.factor_study import (
    FactorBucket,
    FactorDay,
    FactorDistribution,
    FactorOptions,
    FactorPair,
    FactorPeriod,
    FactorReport,
    FactorResult,
)

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel


def _ranks(values: np.ndarray) -> np.ndarray:
    """升序平均秩从零起算。相邻值的复权尾差不改变并列组。"""
    order = np.argsort(values)
    v = values[order]
    gap = np.diff(v) > RELATIVE_TOLERANCE * np.maximum(np.abs(v[:-1]), np.abs(v[1:]))
    edges = np.r_[0, np.flatnonzero(gap) + 1, len(v)]
    ranks = np.empty(len(v))
    ranks[order] = np.repeat((edges[1:] + edges[:-1] - 1) * 0.5, np.diff(edges))
    return ranks


def _scale(v: np.ndarray) -> np.ndarray:
    """正比例缩放不改变相关和分组，避免量纲过大导致平方和溢出。"""
    scale = np.max(np.abs(v))
    return v / scale if scale else v


def _corr(x: np.ndarray, y: np.ndarray) -> float | None:
    x, y = _scale(x), _scale(y)
    if np.ptp(x) <= RELATIVE_TOLERANCE or np.ptp(y) <= RELATIVE_TOLERANCE:
        return None
    x, y = x - x.mean(), y - y.mean()
    r = float((x @ y) / np.sqrt((x @ x) * (y @ y)))
    if abs(r) <= RELATIVE_TOLERANCE:
        return 0.0
    return max(-1.0, min(1.0, r))


def _paired(x: np.ndarray, y: np.ndarray, minimum: int) -> tuple[float | None, float | None]:
    """数值和秩相关均在各自配对完整的当日交集内计算。"""
    if len(x) < minimum:
        return None, None
    corr = _corr(x, y)
    if corr is None:
        return None, None
    return corr, _corr(_ranks(x), _ranks(y))


def _distribution(values: list[float]) -> FactorDistribution:
    n = len(values)
    mean = fmean(values) if n else None
    std = stdev(values) if n >= 2 else None
    if std and not price_relation(max(values), min(values)):
        std = 0.0
    return FactorDistribution(
        days=n, mean=mean, std=std, ir=mean / std if mean is not None and std else None,
        positive_ratio_pct=100 * sum(x > 0 for x in values) / n if n else None,
    )


@dataclass
class _Exposure:
    values: np.ndarray
    missing_factor: int
    missing_control: int
    singleton: int
    bins: np.ndarray | None


def _exposure(
    values: np.ndarray, industries: np.ndarray | None, cap: np.ndarray | None, options: FactorOptions,
) -> _Exposure:
    """行业和对数市值只调整当日因子，不因未来停牌、退市或资料缺失改变样本。"""
    known = np.isfinite(values)
    missing_factor = len(values) - int(known.sum())
    if cap is not None:
        known &= np.isfinite(cap) & (cap > 0)
    if industries is not None:
        known &= industries >= 0
    missing_control = len(values) - missing_factor - int(known.sum())
    singleton = 0
    group = counts = None
    if industries is not None:
        sizes = np.bincount(industries[known])
        singleton = int(np.count_nonzero(sizes == 1))
        known[known] = sizes[industries[known]] >= 2
        group = industries[known]
        counts = np.maximum(np.bincount(group), 1)

    def demean(x: np.ndarray) -> np.ndarray:
        if group is None or counts is None:
            return x - x.mean()
        return x - (np.bincount(group, weights=x) / counts)[group]

    scores = np.full(len(values), np.nan)
    bins = None
    if known.any():
        x = _scale(values[known])
        if industries is not None or cap is not None:
            x = demean(x)
            if cap is not None:
                # 先在行业内同时对两列去均值，再对剩余市值差异做一次最小二乘投影。
                size = demean(np.log(cap[known]))
                if np.max(np.abs(size)) > RELATIVE_TOLERANCE:
                    x -= size * ((size @ x) / (size @ size))
            # 因子完全由控制项解释时，避免把浮点残差当成新的横截面差异。
            x[np.abs(x) <= RELATIVE_TOLERANCE] = 0.0
        scores[known] = x
        if len(x) >= options.min_members and price_relation(float(x.max()), float(x.min())):
            rank = _ranks(x)
            bins = np.minimum((rank * options.buckets / (len(x) - 1)).astype(int), options.buckets - 1)
    return _Exposure(scores, missing_factor, missing_control, singleton, bins)


@dataclass
class _Bucket:
    assigned: int = 0
    pending: int = 0
    complete: int = 0
    days: int = 0
    returns: float = 0.0
    ratios: float = 0.0

    def result(self, number: int) -> FactorBucket:
        return FactorBucket(
            bucket=number, assigned=self.assigned, pending=self.pending, complete=self.complete,
            missing=self.assigned - self.pending - self.complete, days=self.days,
            mean_return_pct=self.returns / self.days if self.days else None,
            positive_ratio_pct=self.ratios / self.days if self.days else None,
        )


@dataclass
class _Stats:
    groups: list[_Bucket]
    counts: Counter[str] = field(default_factory=Counter)
    ic: list[float] = field(default_factory=list)
    rank_ic: list[float] = field(default_factory=list)
    spread: list[float] = field(default_factory=list)

    def add(self, day: FactorDay, pending: list[int], positive: list[int], minimum: int) -> None:
        self.counts["dates"] += 1
        for name in ("events", "missing_factor", "missing_control", "singleton", "usable", "complete", "pending", "missing"):
            self.counts[name] += getattr(day, name)
        if day.period == "crossing":
            self.counts["crossing"] += day.usable
            self.counts["crossing_complete"] += day.complete
        if day.usable < minimum:
            self.counts["too_few"] += day.usable
        elif not any(day.assigned):
            self.counts["constant"] += day.usable
        for values, observation in ((self.ic, day.ic), (self.rank_ic, day.rank_ic), (self.spread, day.spread_pp)):
            if observation is not None:
                values.append(observation)
        for i, block in enumerate(self.groups):
            block.assigned += day.assigned[i]
            block.pending += pending[i]
            block.complete += day.counts[i]
            mean = day.means_pct[i]
            if mean is not None:
                block.days += 1
                block.returns += mean
                block.ratios += 100 * positive[i] / day.counts[i]

    def result(self, name: str, window: int, period: FactorPeriod) -> FactorResult:
        c = self.counts
        return FactorResult(
            field=name, window=window, period=period, dates=c["dates"], events=c["events"],
            missing_factor=c["missing_factor"], missing_control=c["missing_control"], singleton=c["singleton"],
            usable=c["usable"], complete=c["complete"], pending=c["pending"], missing=c["missing"],
            crossing=c["crossing"], crossing_complete=c["crossing_complete"],
            too_few=c["too_few"], constant=c["constant"], ic=_distribution(self.ic),
            rank_ic=_distribution(self.rank_ic), spread_pp=_distribution(self.spread),
            buckets=[block.result(i+1) for i, block in enumerate(self.groups)],
        )


def _daily(
    panel: ProgramPanel, j: int, rows: np.ndarray, name: str, exposure: _Exposure,
    options: FactorOptions, window: int, split: int | None,
) -> tuple[FactorDay, list[int], list[int]]:
    usable = np.isfinite(exposure.values)
    ids = rows[usable]
    path = panel.forward(window)
    col = j - path.start
    complete = path.complete[ids, col]
    pending = path.pending[ids, col]
    y = path.returns[ids, col][complete]
    ic, rank_ic = _paired(exposure.values[usable][complete], y, options.min_members)
    k = options.buckets
    bins = exposure.bins
    means: list[float | None] = [None] * k
    if bins is None:
        assigned = counts = waiting = positive = [0] * k
    else:
        assigned = np.bincount(bins, minlength=k).tolist()
        waiting = np.bincount(bins[pending], minlength=k).tolist()
        done = bins[complete]
        counts = np.bincount(done, minlength=k).tolist()
        positive = np.bincount(done[y > 0], minlength=k).tolist()
        sums = np.bincount(done, weights=y, minlength=k)
        means = [float(sums[i]/n) if n else None for i, n in enumerate(counts)]
    low, high = means[0], means[-1]
    spread = None
    if low is not None and high is not None:
        spread = high - low if price_relation(high, low) else 0.0
    return FactorDay(
        date=panel.points[j], field=name, window=window, events=len(rows),
        period="all" if split is None else "validation" if j >= split else "train" if j + window < split else "crossing",
        missing_factor=exposure.missing_factor, missing_control=exposure.missing_control,
        singleton=exposure.singleton, usable=len(ids), complete=len(y), pending=int(pending.sum()),
        missing=int(path.missing[ids, col].sum()), ic=ic, rank_ic=rank_ic,
        assigned=assigned, counts=counts, means_pct=means, spread_pp=spread,
    ), waiting, positive


@dataclass
class _Pair:
    dates: int = 0
    events: int = 0
    matched: int = 0
    pearson: list[float] = field(default_factory=list)
    spearman: list[float] = field(default_factory=list)

    def add(self, events: int, matched: int, r: float | None, rho: float | None) -> None:
        self.dates += 1
        self.events += events
        self.matched += matched
        if r is not None:
            self.pearson.append(r)
        if rho is not None:
            self.spearman.append(rho)

    def result(self, left: str, right: str, period: FactorPeriod) -> FactorPair:
        return FactorPair(
            left=left, right=right, period=period, dates=self.dates,
            events=self.events, matched=self.matched,
            pearson=_distribution(self.pearson), spearman=_distribution(self.spearman),
        )


def study_factors(
    panel: ProgramPanel, matches: np.ndarray, options: FactorOptions, *, selected: np.ndarray | None = None,
) -> FactorReport:
    """按交易日独立分组，再对有有效数据的日期等权统计。"""
    program = panel.program
    assert program.paths is not None
    windows = program.paths.windows
    if selected is None:
        selected, _ = select_events(matches, panel.eligible, program, panel.excluded, panel.active)
    boundary = options.validation_start or (program.sweep.validation_start if program.sweep else None)
    split = panel.points.index(boundary) if boundary is not None else None
    periods: list[FactorPeriod] = ["all"] if split is None else ["all", "train", "validation"]
    stats = {
        (name, w, p): _Stats([_Bucket() for _ in range(options.buckets)])
        for name in options.fields for w in windows for p in periods
    }
    pairs = list(combinations(options.fields, 2)) if options.pairs else []
    correlations = {(a, b, p): _Pair() for a, b in pairs for p in periods}
    daily = []
    for j in np.flatnonzero(panel.eligible).tolist():
        rows = np.flatnonzero(selected[:, j])
        industries = None
        if options.industry_neutral:
            names = [panel._industry(int(i), j) or None for i in rows]
            industries = pd.factorize(np.asarray(names, dtype=object))[0]
        cap = panel.values[options.size_field][rows, j] if options.size_field else None
        exposures = {}
        for name in options.fields:
            exposure = _exposure(panel.values[name][rows, j], industries, cap, options)
            exposures[name] = exposure.values
            for w in windows:
                day, waiting, positive = _daily(panel, j, rows, name, exposure, options, w, split)
                stats[name, w, "all"].add(day, waiting, positive, options.min_members)
                if day.period in {"train", "validation"}:
                    stats[name, w, day.period].add(day, waiting, positive, options.min_members)
                if options.daily:
                    daily.append(day)
        for a, b in pairs:
            x, y = exposures[a], exposures[b]
            both = np.isfinite(x) & np.isfinite(y)
            n = int(both.sum())
            r, rho = _paired(x[both], y[both], options.min_members)
            correlations[a, b, "all"].add(len(rows), n, r, rho)
            if split is not None:
                period: FactorPeriod = "train" if j < split else "validation"
                correlations[a, b, period].add(len(rows), n, r, rho)

    return FactorReport(
        fields=options.fields, windows=windows, buckets=options.buckets, min_members=options.min_members,
        industry_neutral=options.industry_neutral, size_field=options.size_field, validation_start=boundary,
        results=[acc.result(*key) for key, acc in stats.items()],
        correlations=[pair.result(*key) for key, pair in correlations.items()], daily=daily,
        notes=[
            "主事件入样后按当日因子分组。控制项仅调整因子，后续复权收盘变化按原值统计，不含成交成本。",
            "每日先按完整路径算数值与秩相关，再按有效日期等权。窗口重叠或反复比较会影响解释，历史价格不预示未来，不构成投资建议。",
        ],
    )
