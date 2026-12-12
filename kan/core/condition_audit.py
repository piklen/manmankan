"""以固定主事件为共同分母，核对附加条件的单独、顺序和边际影响。"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING, Literal

import numpy as np

from kan.core.event_samples import select_events
from kan.domain.condition_audit import (
    AuditComparison,
    AuditMode,
    AuditReport,
    AuditStats,
    AuditTracePage,
    AuditTraceQuery,
    AuditTraceRow,
    AuditTraceWindow,
    AuditWindow,
    ConditionAudit,
    RuleAudit,
    RuleOverlap,
)

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel


@dataclass(frozen=True)
class _Groups:
    kept: np.ndarray
    removed: np.ndarray
    unknown: np.ndarray

    @classmethod
    def split(cls, pool: np.ndarray, passed: np.ndarray, unknown: np.ndarray) -> _Groups:
        return cls(pool & passed, pool & ~(passed | unknown), pool & unknown)


def _difference(after: float | None, before: float | None) -> float | None:
    return after - before if after is not None and before is not None else None


@dataclass(frozen=True)
class _Window:
    window: int
    returns: np.ndarray
    pending: np.ndarray
    missing: np.ndarray

    def stats(self, group: np.ndarray) -> AuditStats:
        values = self.returns[group]
        valid = values[np.isfinite(values)]
        n = len(valid)
        positive = int(np.count_nonzero(valid > 0))
        return AuditStats(
            complete=n, pending=int(np.count_nonzero(group & self.pending)),
            missing=int(np.count_nonzero(group & self.missing)), positive=positive,
            positive_ratio_pct=100 * positive / n if n else None,
            mean_return_pct=float(valid.mean()) if n else None,
            median_return_pct=float(np.median(valid)) if n else None,
        )

    def compare(self, groups: _Groups) -> AuditWindow:
        kept = self.stats(groups.kept)
        removed = self.stats(groups.removed)
        # 先合并股票日再取中位数，不能用两组统计量的平均值代替原池分布。
        known = self.stats(groups.kept | groups.removed)
        return AuditWindow(
            window=self.window, known=known, kept=kept, removed=removed,
            unknown=self.stats(groups.unknown),
            positive_delta_pp=_difference(kept.positive_ratio_pct, known.positive_ratio_pct),
            mean_delta_pp=_difference(kept.mean_return_pct, known.mean_return_pct),
            median_delta_pp=_difference(kept.median_return_pct, known.median_return_pct),
        )


def _compare(groups: _Groups, windows: list[_Window]) -> AuditComparison:
    kept, removed, unknown = (int(np.count_nonzero(group)) for group in (groups.kept, groups.removed, groups.unknown))
    return AuditComparison(
        total=kept + removed + unknown, kept=kept, removed=removed, unknown=unknown,
        windows=[window.compare(groups) for window in windows],
    )


def _overlap(names: list[str], passed: list[np.ndarray], unknown: list[np.ndarray]) -> list[RuleOverlap]:
    rows = []
    for a, b in combinations(range(len(names)), 2):
        valid = ~(unknown[a] | unknown[b])
        known = int(np.count_nonzero(valid))
        left, right = valid & ~passed[a], valid & ~passed[b]
        both = int(np.count_nonzero(left & right))
        only_left = int(np.count_nonzero(left)) - both
        only_right = int(np.count_nonzero(right)) - both
        union = only_left + only_right + both
        rows.append(RuleOverlap(
            left=names[a], right=names[b], known=known, unknown=len(valid) - known,
            both_kept=known - union, both_removed=both, only_left_removed=only_left, only_right_removed=only_right,
            overlap_pct=100 * both / union if union else None,
        ))
    return rows


_Status = Literal["kept", "removed", "unknown", "unselected", "unreached"]
_STATUSES: tuple[_Status, ...] = ("unselected", "unreached", "kept", "removed", "unknown")


def _trace_reason(
    panel: ProgramPanel, matches: np.ndarray, i: int | None, j: int, status: _Status, in_scope: bool,
) -> str | None:
    if status == "unreached":
        return "未通过进入这一步所需的其他条件，或其状态未知"
    if status != "unselected":
        return None
    if not in_scope or i is None:
        return "当日不在研究范围内"
    if not panel.eligible[j]:
        return "不在指定入样日期内"
    if not np.isfinite(matches[i, j]):
        return "基础事件未知，请核对行情、指标窗口和参照范围"
    if matches[i, j] == 0:
        return "基础事件不成立"
    if panel.program.sample_policy == "first":
        if j == 0 or not np.isfinite(matches[i, j - 1]):
            return "前一交易日无法判断，不能确认首次满足"
        return "前一交易日已经满足，未重复采样"
    return "位于同一股票前次入样的不重叠窗口内"


def _row(
    panel: ProgramPanel, matches: np.ndarray, rules: list[str], symbol: str, i: int | None, j: int,
    status: _Status, windows: list[int],
) -> AuditTraceRow:
    point = panel.points[j]
    in_scope = i is not None and (panel.active is None or bool(panel.active[i, j]))
    sampled = status != "unselected"
    name = industry = matched = None
    values: dict[str, float | bool | None] = {}
    counts: dict[str, int] = {}
    paths = []
    if in_scope and i is not None:
        name = panel.history.names[i, j] if panel.history else panel.members[i][1]
        industry = panel._industry(i, j)
        if np.isfinite(matches[i, j]):
            matched = bool(matches[i, j])
        values = panel._values(i, j)
        for key in ("open", "high", "low", "close", "volume"):
            x = panel.values[key][i, j]
            values[key] = float(x) if np.isfinite(x) else None
        counts = {key: int(sizes[i, j]) for key, sizes in panel.counts.items()}
        if sampled:
            for n in windows:
                path = panel.forward(n)
                col = j - path.start
                paths.append(AuditTraceWindow(
                    window=n,
                    status="complete" if path.complete[i, col] else "pending" if path.pending[i, col] else "missing",
                    return_pct=float(path.returns[i, col]) if path.complete[i, col] else None,
                ))
    return AuditTraceRow(
        symbol=symbol, date=point, name=name, industry=industry, in_scope=in_scope,
        eligible=bool(panel.eligible[j]), matched=matched, sampled=sampled, status=status,
        reason=_trace_reason(panel, matches, i, j, status, in_scope),
        failed=[key for key in rules if values.get(key) is False],
        unknown=[key for key in rules if in_scope and values[key] is None],
        values=values, peer_counts=counts, windows=paths,
    )


def _trace(
    panel: ProgramPanel, matches: np.ndarray, rules: list[str], query: AuditTraceQuery,
    selected: np.ndarray, groups: _Groups,
) -> AuditTracePage:
    """只筛展示行，不让反例查询、指定代码或分页影响研究范围、采样与统计。"""
    dates = set(query.dates)
    start_index = max(0, len(panel.points) - panel.program.lookback_days)
    date_indices = [
        j for j in reversed(range(start_index, len(panel.points))) if not dates or panel.points[j] in dates
    ]
    by_code = {code: i for i, (code, _) in enumerate(panel.members)}
    symbols = sorted(query.codes) if query.codes else list(by_code)
    # 指定代码时，显式保留范围外及基础事件未入样的股票日。
    indices = np.array([by_code.get(symbol, -1) for symbol in symbols], dtype=int)
    status = np.zeros(selected.shape, dtype=np.int8)
    status[selected] = np.select([groups.kept, groups.removed, groups.unknown], [2, 3, 4], default=1)
    counted = np.zeros(len(_STATUSES), dtype=bool)
    if query.status == "all":
        counted[:] = True
        if not query.codes:
            counted[:2] = False
    else:
        counted[_STATUSES.index(query.status)] = True
    if query.outcome:
        counted[0] = False
    windows = panel.program.paths.windows if panel.program.paths else []
    if query.window:
        windows = [query.window]

    rows: list[AuditTraceRow] = []
    total = 0
    present = indices >= 0
    for j in date_indices:
        decisions = np.zeros(len(indices), dtype=np.int8)
        decisions[present] = status[indices[present], j]
        show = counted[decisions]
        if query.outcome and query.window and show.any():
            path = panel.forward(query.window)
            outcome = query.outcome
            values = path.returns[:, j - path.start]
            if outcome == "positive":
                condition = values > 0
            elif outcome == "negative":
                condition = values < 0
            elif outcome == "flat":
                condition = values == 0
            else:
                condition = getattr(path, outcome)[:, j - path.start]
            show[present] &= condition[indices[present]]
        picks = np.flatnonzero(show)
        start = max(0, query.offset - total)
        total += len(picks)
        for k in picks[start:start + query.limit - len(rows)]:
            rows.append(_row(
                panel, matches, rules, symbols[k], by_code.get(symbols[k]), j, _STATUSES[decisions[k]], windows,
            ))
    return AuditTracePage(total=total, offset=query.offset, truncated=total > len(rows), rows=rows)


def audit_conditions(
    panel: ProgramPanel, matches: np.ndarray, options: ConditionAudit, *, selected: np.ndarray | None = None,
) -> AuditReport:
    if selected is None:
        selected, _ = select_events(matches, panel.eligible, panel.program, panel.excluded, panel.active)

    # 面板只压缩一次，后续每个布尔向量都以相同的股票日为坐标。
    passed, unknown = [], []
    unmet = np.zeros(np.count_nonzero(selected), dtype=np.uint8)
    any_unknown = np.zeros_like(unmet, dtype=bool)
    for name in options.rules:
        state = panel.values[name][selected]
        passed.append(state == 1)
        unknown.append(~np.isfinite(state))
        unmet += ~passed[-1]
        any_unknown |= unknown[-1]

    windows = []
    for n in panel.program.paths.windows if panel.program.paths else []:
        path = panel.forward(n)
        sampled = selected[:, path.start:]
        windows.append(_Window(n, path.returns[sampled], path.pending[sampled], path.missing[sampled]))

    base = np.ones_like(unmet, dtype=bool)
    all_rules = _Groups.split(base, unmet == 0, any_unknown)
    trace_groups = all_rules

    def contrast(k: int, mode: AuditMode, pool: np.ndarray) -> AuditComparison:
        nonlocal trace_groups
        groups = _Groups.split(pool, passed[k], unknown[k])
        if options.trace and options.trace.rule == options.rules[k] and options.trace.mode == mode:
            trace_groups = groups
        return _compare(groups, windows if options.detail in ("all", mode) else [])

    prefix = base.copy()
    rows = []
    for k, name in enumerate(options.rules):
        # 未通过数只来自本项时，其余项都明确通过。未知也不视为通过。
        others_passed = unmet == (~passed[k]).astype(np.uint8)
        rows.append(RuleAudit(
            name=name, standalone=contrast(k, "standalone", base), funnel=contrast(k, "funnel", prefix),
            marginal=contrast(k, "marginal", others_passed),
        ))
        prefix &= passed[k]
    return AuditReport(
        overall=_compare(all_rules, windows), rules=rows,
        pairs=_overlap(options.rules, passed, unknown) if options.pairs else [],
        trace=_trace(panel, matches, options.rules, options.trace, selected, trace_groups) if options.trace else None,
    )
