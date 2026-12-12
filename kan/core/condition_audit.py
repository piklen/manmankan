"""以固定主事件为共同分母，核对附加条件的单独、顺序和边际影响。"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

import numpy as np

from kan.core.audit_trace import AuditSnapshot
from kan.core.event_samples import select_events
from kan.domain.condition_audit import (
    AuditComparison,
    AuditMode,
    AuditReport,
    AuditStats,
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

    def contrast(k: int, mode: AuditMode, pool: np.ndarray) -> AuditComparison:
        groups = _Groups.split(pool, passed[k], unknown[k])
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
        trace=AuditSnapshot.view(panel, matches, selected, options.rules).query(options.trace) if options.trace else None,
    )
