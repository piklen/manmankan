"""研究程序截止日对比。使用已有交易日与矩阵，不因选了几只股票就缩小同行范围。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from kan.core.profile_paths import price_path, swing_legs
from kan.core.returns import change_pct
from kan.core.swings import RELATIVE_TOLERANCE, price_relation
from kan.domain.profiles import (
    ProfileBreadth,
    ProfileColumn,
    ProfileGroup,
    ProfileOptions,
    ProfilePosition,
    ProfileReport,
    ProfileReturnPosition,
    ProfileRow,
    ProfileWindow,
)

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel


def _number(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


def _difference(value: float | None, base: float | None) -> float | None:
    if value is None or base is None:
        return None
    return value - base if price_relation(value, base) else 0.0


def _returns(close: np.ndarray, n: int, lag: int = 0) -> np.ndarray:
    """只计算截止日或前段终点的截面，不为每只股票滚动整个历史。"""
    end = close.shape[1] - lag
    result = np.full(len(close), np.nan)
    if end > n:
        sample = close[:, end - n - 1:end]
        known = np.isfinite(sample).all(axis=1)
        result[known] = change_pct(sample[known, -1], sample[known, 0])
    return result


class _Distribution:
    """对每个分组、字段只排序一次。与公式的并列最小名次和升序平均秩口径一致。"""

    def __init__(self, values: np.ndarray):
        self.sorted = np.sort(values[np.isfinite(values)])
        self.median = float(np.median(self.sorted)) if len(self.sorted) else None
        # 与因子分组一样，复权运算只产生浮点尾差的相邻值共享一段名次。
        absolute = np.abs(self.sorted)
        gaps = np.diff(self.sorted) > RELATIVE_TOLERANCE * np.maximum(absolute[:-1], absolute[1:])
        self.edges = np.r_[0, np.flatnonzero(gaps) + 1, len(self.sorted)]

    def position(self, value: float | None) -> ProfilePosition:
        values = self.sorted
        count = len(values)
        rank = percentile = None
        if value is not None:
            index = values.searchsorted(value)
            group = self.edges.searchsorted(index, side="right") - 1
            left, right = int(self.edges[group]), int(self.edges[group + 1])
            rank = count - right + 1
            if count > 1:
                percentile = ((left + right - 1) / 2) * 100 / (count - 1)
        return ProfilePosition(
            count=count, rank=rank, percentile=percentile,
            median_delta=_difference(value, self.median) if count > 1 else None,
        )


class _Period:
    """当日全体与前后可比较者分别排序，避免成员增减造成虚假的百分位移动。"""

    def __init__(
        self, panel: ProgramPanel, indices: np.ndarray, industry: str | None,
        window: int, current: np.ndarray, previous: np.ndarray,
    ):
        self.window = window
        now, prior = current[indices], previous[indices]
        self.current = _Distribution(now)
        paired = np.isfinite(prior) & np.isfinite(now)
        if panel.history and len(panel.points) > window:
            paired &= panel.history.active[indices, -window - 1]
            if industry is not None:
                paired &= panel.history.industries[indices, -window - 1] == industry
        self.indices = indices[paired]
        self.latest, self.earlier = _Distribution(now[paired]), _Distribution(prior[paired])
        self.became = int(((now > 0) & (prior <= 0) & paired).sum())
        self.ceased = int(((now <= 0) & (prior > 0) & paired).sum())

    def position(self, index: int, value: float | None, prior: float | None) -> ProfileReturnPosition:
        count = len(self.indices)
        delta = None
        if count > 1 and index in self.indices:
            delta = _difference(
                self.latest.position(value).percentile, self.earlier.position(prior).percentile,
            )
        return ProfileReturnPosition(
            **self.current.position(value).model_dump(), paired=count, percentile_change_pp=delta,
        )

    def breadth(self, scope_median: float | None) -> ProfileBreadth:
        values = self.current.sorted
        positive = values[values > 0]
        count = len(self.indices)
        return ProfileBreadth(
            window=self.window, available=len(values), positive=len(positive),
            positive_pct=len(positive) * 100 / len(values) if len(values) else None,
            median_return_pct=self.current.median, relative_pp=_difference(self.current.median, scope_median),
            max_gain_share_pct=float(positive[-1] / positive.sum() * 100) if len(positive) else None,
            paired=count,
            previous_positive_pct=int((self.earlier.sorted > 0).sum()) * 100 / count if count else None,
            current_positive_pct=int((self.latest.sorted > 0).sum()) * 100 / count if count else None,
            breadth_delta_pp=(self.became - self.ceased) * 100 / count if count else None,
            became_positive=self.became, ceased_positive=self.ceased,
        )


@dataclass
class _Peers:
    periods: dict[int, _Period]
    columns: dict[str, _Distribution]


def build_profiles(panel: ProgramPanel, matches: np.ndarray, options: ProfileOptions) -> ProfileReport:
    """一次计算全池横截面。价格路径、波段和逐列比较只为指定页和参照股展开。"""
    points, members = panel.points, panel.members
    # 扩展研究中的 values 为逐日原价；跨日计算使用未除基准因子的复权乘积。
    prices = panel.path_prices or panel.values
    close = np.where(np.isfinite(panel.values["close"]), prices["close"], np.nan)
    active = panel.active[:, -1] if panel.active is not None else np.ones(len(members), dtype=bool)
    by_code = {code: i for i, (code, _) in enumerate(members) if active[i]}
    reference = by_code.get(options.reference) if options.reference else None
    selected = options.codes or [code for code, i in by_code.items() if matches[i, -1] == 1]
    page = selected[options.offset:options.offset + options.limit]
    columns = {name: panel.values[name][:, -1] for name in options.columns}
    current = {n: _returns(close, n) for n in options.windows}
    previous = {n: _returns(close, n, n) for n in options.windows}

    by_industry: dict[str, list[int]] = defaultdict(list)
    for i in by_code.values():
        name = panel.industries[i]
        if name:
            by_industry[name].append(i)

    def peers(indices: np.ndarray, name: str | None = None) -> _Peers:
        return _Peers(
            periods={n: _Period(panel, indices, name, n, current[n], previous[n]) for n in current},
            columns={key: _Distribution(values[indices]) for key, values in columns.items()},
        )

    scope_indices = np.flatnonzero(active)
    scope = peers(scope_indices)

    def aggregate(indices: np.ndarray, group: _Peers, name: str | None = None) -> ProfileGroup:
        flags = matches[indices, -1]
        return ProfileGroup(
            industry=name, total=len(indices), evaluated=int(np.isfinite(flags).sum()),
            matched=int((flags == 1).sum()), windows=[
                period.breadth(scope.periods[n].current.median if name else None)
                for n, period in group.periods.items()
            ],
        )

    industries: list[ProfileGroup] = []
    industry_peers: dict[str, _Peers] = {}
    shown = [*page, *([options.reference] if options.reference else [])]
    required = {panel.industries[by_code[code]] for code in shown if code in by_code}
    for name in sorted(by_industry):
        if not options.industries and name not in required:
            continue
        indices = np.asarray(by_industry[name])
        group = peers(indices, name)
        if options.industries:
            industries.append(aggregate(indices, group, name))
        if name in required:
            industry_peers[name] = group

    def difference(values: np.ndarray, value: float | None) -> float | None:
        return _difference(value, _number(values[reference])) if reference is not None else None

    def window(i: int, n: int, industry: _Peers | None) -> ProfileWindow:
        value = _number(current[n][i])
        prior = _number(previous[n][i])
        start = points[-n - 1] if len(points) > n else None
        sample = close[i, -n - 1:]
        dates = points[-n - 1:]
        path = swings = missing = None
        if value is None:
            gaps = np.flatnonzero(~np.isfinite(sample))
            if len(gaps):
                missing = dates[gaps[0]]
        else:
            if options.details:
                path = price_path(dates, sample, prices["open"][i, -n - 1:], panel.values["volume"][i, -n - 1:])
            if options.swings:
                swings = swing_legs(dates, sample, panel.program.swing_reversal_pct)
        return ProfileWindow(
            window=n, start_date=start, previous_start_date=points[-2 * n - 1] if len(points) > 2 * n else None,
            return_pct=value, previous_return_pct=prior, change_pp=_difference(value, prior),
            reference_pp=difference(current[n], value), scope=scope.periods[n].position(i, value, prior),
            industry=industry.periods[n].position(i, value, prior) if industry else None,
            missing_date=missing, path=path, swings=swings,
        )

    def row(code: str) -> ProfileRow:
        i = by_code.get(code)
        if i is None:
            return ProfileRow(
                symbol=code, name=None, industry=None, in_scope=False,
                matched=None, close=None, columns={}, windows=[],
            )
        name = panel.industries[i]
        industry = industry_peers.get(name) if name else None
        metrics = {}
        for key, column in columns.items():
            value = _number(column[i])
            metrics[key] = ProfileColumn(
                value=value, reference_delta=difference(column, value),
                scope=scope.columns[key].position(value),
                industry=industry.columns[key].position(value) if industry else None,
            )
        flag = matches[i, -1]
        return ProfileRow(
            symbol=code, name=members[i][1], industry=name, in_scope=True,
            matched=bool(flag) if np.isfinite(flag) else None, close=_number(panel.values["close"][i, -1]),
            columns=metrics, windows=[window(i, n, industry) for n in options.windows],
        )

    total = aggregate(scope_indices, scope)
    return ProfileReport(
        as_of=points[-1], basis="historical" if panel.history else "frozen" if panel.program.frozen_scope else "current",
        total=total.total, matched=total.matched, unclassified=total.total - sum(map(len, by_industry.values())),
        selected=len(selected), offset=options.offset, limit=options.limit, truncated=len(selected) > len(page),
        scope=total, industries=industries, reference=row(options.reference) if options.reference else None,
        rows=[row(code) for code in page],
    )
