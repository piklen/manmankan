"""事件入样与分组。只接触信号当日和更早的数据，后续路径不参与选样。"""
from __future__ import annotations

from bisect import bisect_right
from datetime import date

import numpy as np

from kan.core.swings import price_relation
from kan.domain.programs import (
    DayChanges,
    DayCodes,
    ProgramBuckets,
    ProgramCoverage,
    ProgramDay,
    ResearchProgram,
)


def sample_mask(program: ResearchProgram, points: list[date]) -> np.ndarray:
    """预热期保留在计算矩阵中。指定日期只限制可以成为事件起点的交易日。"""
    eligible = np.zeros(len(points), dtype=bool)
    window = points[-program.lookback_days:]
    dates = program.analysis.sample_dates if program.analysis else []
    if dates:
        invalid = sorted(set(dates).difference(window))
        if invalid:
            raise ValueError(f"入样日 {invalid[0]} 不在本次历史范围的市场交易日内，请核对截止日和 lookback_days")
        chosen = set(dates)
        eligible[-len(window):] = [day in chosen for day in window]
    else:
        eligible[-len(window):] = True
    return eligible


def select_events(
    matches: np.ndarray, eligible: np.ndarray, program: ResearchProgram, excluded_st: int, active: np.ndarray | None = None,
    *, quoted: np.ndarray | None = None,
) -> tuple[np.ndarray, ProgramCoverage]:
    """先按各自信号独立取样，再做组间比较。当前命中不要求是采样日。"""
    selected = (matches == 1) & eligible
    historical_matched = int(selected.sum())
    if program.sample_policy == "first":
        selected[:, 0] = False
        selected[:, 1:] &= matches[:, :-1] == 0
    elif program.sample_policy == "non_overlapping":
        assert program.paths is not None
        span = max(program.paths.windows)
        for row in selected:
            end = -1
            for index in np.flatnonzero(row).tolist():
                if index <= end:
                    row[index] = False
                else:
                    end = index + span
    total = len(matches) if active is None else int(active[:, -1].sum())
    evaluated = int(np.isfinite(matches[:, -1]).sum())
    return selected, ProgramCoverage(
        total=total, evaluated=evaluated, matched=int((matches[:, -1] == 1).sum()),
        missing=total - evaluated, excluded_st=excluded_st,
        historical_total=total * int(eligible.sum()) if active is None else int(active[:, eligible].sum()),
        historical_evaluated=int((np.isfinite(matches) & eligible).sum()),
        historical_quoted=int(((quoted if active is None else quoted & active) & eligible).sum()) if quoted is not None else None,
        historical_matched=historical_matched, events=int(selected.sum()),
    )


def daily_timeline(
    members: list[tuple[str, str]], points: list[date], lookback: int, matches: np.ndarray,
    selected: np.ndarray, eligible: np.ndarray, active: np.ndarray | None,
) -> list[ProgramDay]:
    """匹配按相邻市场交易日比较。入样日期和采样规则只影响每天的事件数。"""
    codes = np.asarray([code for code, _ in members], dtype=object)
    scope = active if active is not None else np.broadcast_to(True, matches.shape)
    result = []
    for j in range(max(0, len(points) - lookback), len(points)):
        current = matches[:, j]
        hit = current == 1
        total = int(scope[:, j].sum())
        evaluated = int(np.isfinite(current).sum())
        matched = int(hit.sum())
        changes = None
        if j == 0:
            # 交易日历到头了，无法把首日名单解释成新增或缺失。
            groups = DayCodes(
                baseline=codes[hit].tolist(), entered=[], continued=[], exited=[],
                previous_unknown=[], current_unknown=[], joined=[], left=[],
            )
        else:
            previous = matches[:, j - 1]
            before = previous == 1
            groups = DayCodes(
                baseline=[],
                entered=codes[hit & (previous == 0)].tolist(),
                continued=codes[hit & before].tolist(),
                exited=codes[before & (current == 0)].tolist(),
                previous_unknown=codes[hit & scope[:, j - 1] & ~np.isfinite(previous)].tolist(),
                current_unknown=codes[before & scope[:, j] & ~np.isfinite(current)].tolist(),
                joined=codes[hit & ~scope[:, j - 1]].tolist(),
                left=codes[before & ~scope[:, j]].tolist(),
            )
            changes = DayChanges(
                comparable=int((np.isfinite(previous) & np.isfinite(current)).sum()),
                entered=len(groups.entered), continued=len(groups.continued), exited=len(groups.exited),
                previous_unknown=len(groups.previous_unknown), current_unknown=len(groups.current_unknown),
                joined=len(groups.joined), left=len(groups.left),
            )
        result.append(ProgramDay(
            date=points[j], previous_date=points[j - 1] if j else None,
            total=total, evaluated=evaluated, missing=total - evaluated, matched=matched,
            matched_pct=100 * matched / evaluated if evaluated else None,
            eligible=bool(eligible[j]), events=int(selected[:, j].sum()), changes=changes, codes=groups,
        ))
    return result


def detail_positions(selected: np.ndarray, offset: int, limit: int) -> set[tuple[int, int]]:
    """只为需要展示的事件分配行对象，顺序为日期降序、代码升序。"""
    positions: set[tuple[int, int]] = set()
    for j in reversed(range(selected.shape[1])):
        indices = np.flatnonzero(selected[:, j])
        if offset >= len(indices):
            offset -= len(indices)
            continue
        positions.update((int(i), j) for i in indices[offset:offset + limit - len(positions)])
        if len(positions) == limit:
            break
        offset = 0
    return positions


def group_key(
    group: str | ProgramBuckets, day: date, industry: str | None, values: dict[str, np.ndarray], i: int, j: int,
) -> tuple[int, str]:
    """键的第一项保证数值组按实际边界排序，未知值单列。"""
    if isinstance(group, ProgramBuckets):
        x = values[group.metric][i, j]
        if not np.isfinite(x):
            return len(group.cuts) + 1, "缺值"
        index = bisect_right(group.cuts, x)
        while index < len(group.cuts) and price_relation(x, group.cuts[index]) == 0:
            index += 1
        lower = str(group.cuts[index - 1]).removesuffix(".0") if index else None
        upper = str(group.cuts[index]).removesuffix(".0") if index < len(group.cuts) else None
        if lower is None:
            return index, f"< {upper}"
        if upper is None:
            return index, f"≥ {lower}"
        return index, f"[{lower}, {upper})"
    if group == "industry":
        return (0, industry) if industry else (1, "未分类")
    return 0, day.isoformat()[:7] if group == "month" else day.isoformat()
