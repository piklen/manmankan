"""用同一次研究的股票日证据分页追溯。查询只能改变展示，不能改变原始取样。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Literal

import numpy as np

from kan.core.forward_panel import ForwardPanel
from kan.domain.condition_audit import (
    AuditTracePage,
    AuditTraceQuery,
    AuditTraceRow,
    AuditTraceWindow,
)

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel

_Status = Literal["kept", "removed", "unknown", "unselected", "unreached"]
_STATUSES: tuple[_Status, ...] = ("unselected", "unreached", "kept", "removed", "unknown")


@dataclass(frozen=True, repr=False)
class AuditSnapshot:
    """只保留追溯所需的研究期切片。临时视图只用于本轮，跨调用先由 AuditCapture 独立复制。"""

    points: tuple[date, ...]
    rules: tuple[str, ...]
    members: tuple[tuple[str, str], ...]
    industries: tuple[str | None, ...]
    active: np.ndarray | None
    daily_names: np.ndarray | None
    daily_industries: np.ndarray | None
    eligible: np.ndarray
    matches: np.ndarray
    selected: np.ndarray
    previous_known: np.ndarray | None
    values: dict[str, np.ndarray]
    booleans: frozenset[str]
    counts: dict[str, np.ndarray]
    windows: dict[int, ForwardPanel]
    nbytes: int = 0

    @classmethod
    def view(
        cls, panel: ProgramPanel, matches: np.ndarray, selected: np.ndarray, rules: list[str],
    ) -> AuditSnapshot:
        p = panel.program
        start = max(0, len(panel.points) - p.lookback_days)
        # 首次满足需要区分「此前已经满足」和「缺前交易日」。只记录前一天是否可判断。
        previous = None
        if p.sample_policy == "first":
            previous = np.isfinite(matches[:, start - 1]) if start else np.zeros(len(panel.members), bool)
        fields = [*p.metrics, *p.inputs, *p.market, *p.rules, "open", "high", "low", "close", "volume"]
        history = panel.history
        return cls(
            points=tuple(panel.points[start:]), rules=tuple(rules),
            members=tuple(panel.members), industries=tuple(panel.industries),
            active=history.active[:, start:] if history else None,
            daily_names=history.names[:, start:] if history else None,
            daily_industries=history.industries[:, start:] if history else None,
            eligible=panel.eligible[start:], matches=matches[:, start:], selected=selected[:, start:],
            previous_known=previous, values={key: panel.values[key][:, start:] for key in fields},
            booleans=frozenset(panel.booleans),
            counts={key: sizes[:, start:] for key, sizes in panel.counts.items()},
            windows={window: panel.forward(window) for window in p.paths.windows} if p.paths else {},
        )

    def _reason(self, i: int | None, j: int, status: _Status, in_scope: bool) -> str | None:
        if status == "unreached":
            return "未通过进入这一步所需的其他条件，或其状态未知"
        if status != "unselected":
            return None
        if not in_scope or i is None:
            return "当日不在研究范围内"
        if not self.eligible[j]:
            return "不在指定入样日期内"
        if not np.isfinite(self.matches[i, j]):
            return "基础事件未知，请核对行情、指标窗口和参照范围"
        if self.matches[i, j] == 0:
            return "基础事件不成立"
        if self.previous_known is not None:
            known = np.isfinite(self.matches[i, j - 1]) if j else self.previous_known[i]
            if not known:
                return "前一交易日无法判断，不能确认首次满足"
            return "前一交易日已经满足，未重复采样"
        return "位于同一股票前次入样的不重叠窗口内"

    def _row(
        self, symbol: str, i: int | None, j: int, status: _Status, window: int | None,
    ) -> AuditTraceRow:
        in_scope = i is not None and (self.active is None or bool(self.active[i, j]))
        sampled = status != "unselected"
        name = industry = matched = None
        values: dict[str, float | bool | None] = {}
        counts: dict[str, int] = {}
        paths = []
        if in_scope and i is not None:
            name = self.daily_names[i, j] if self.daily_names is not None else self.members[i][1]
            industry = self.daily_industries[i, j] if self.daily_industries is not None else self.industries[i]
            if np.isfinite(self.matches[i, j]):
                matched = bool(self.matches[i, j])
            for key, series in self.values.items():
                x = series[i, j]
                values[key] = None if not np.isfinite(x) else bool(x) if key in self.booleans else float(x)
            counts = {key: int(sizes[i, j]) for key, sizes in self.counts.items()}
            if sampled:
                for n, path in self.windows.items():
                    if window and window != n:
                        continue
                    paths.append(AuditTraceWindow(
                        window=n,
                        status="complete" if path.complete[i, j] else "pending" if path.pending[i, j] else "missing",
                        return_pct=float(path.returns[i, j]) if path.complete[i, j] else None,
                    ))
        return AuditTraceRow(
            symbol=symbol, date=self.points[j], name=name, industry=industry, in_scope=in_scope,
            eligible=bool(self.eligible[j]), matched=matched, sampled=sampled, status=status,
            reason=self._reason(i, j, status, in_scope),
            failed=[key for key in self.rules if values.get(key) is False],
            unknown=[key for key in self.rules if in_scope and values[key] is None],
            values=values, peer_counts=counts, windows=paths,
        )

    def _status(self, query: AuditTraceQuery, indices: np.ndarray | slice) -> np.ndarray:
        """只检查所问视角涉及的布尔值。入口条件未知或失败均未进入此步。"""
        selected = self.selected[indices]
        pool = selected.copy()
        if query.rule:
            if query.mode == "funnel":
                for key in self.rules[:self.rules.index(query.rule)]:
                    pool &= self.values[key][indices] == 1
            elif query.mode == "marginal":
                for key in self.rules:
                    if key != query.rule:
                        pool &= self.values[key][indices] == 1
        passed = pool.copy()
        unknown = np.zeros_like(pool)
        for key in (query.rule,) if query.rule else self.rules:
            state = self.values[key][indices]
            passed &= state == 1
            unknown |= ~np.isfinite(state)
        status = selected.astype(np.int8)
        status[pool] = 3
        status[pool & unknown] = 4
        status[passed] = 2
        return status

    def query(self, query: AuditTraceQuery) -> AuditTracePage:
        if query.rule and query.rule not in self.rules:
            raise ValueError("追溯的 rule 必须列在审查条件中")
        if query.window and query.window not in self.windows:
            raise ValueError("追溯窗口必须列在 paths.windows 中")
        dates = set(query.dates)
        if invalid := dates.difference(self.points):
            raise ValueError(f"追溯日期 {min(invalid)} 不在本次研究区间的市场交易日内")

        by_code = {code: i for i, (code, _) in enumerate(self.members)}
        symbols = sorted(query.codes) if query.codes else list(by_code)
        # 指定代码时保留范围外和未入样股票日，整组查询则只返回该视角的可追溯样本。
        indices = np.array([by_code.get(symbol, -1) for symbol in symbols], dtype=int)
        present = indices >= 0
        subset = indices[present] if query.codes else slice(None)
        status = self._status(query, subset)
        counted = np.zeros(len(_STATUSES), dtype=bool)
        if query.status == "all":
            counted[:] = True
            if not query.codes:
                counted[:2] = False
        else:
            counted[_STATUSES.index(query.status)] = True
        if query.outcome:
            counted[0] = False

        rows: list[AuditTraceRow] = []
        total = 0
        for j in reversed(range(len(self.points))):
            if dates and self.points[j] not in dates:
                continue
            decisions = np.zeros(len(indices), dtype=np.int8)
            decisions[present] = status[:, j]
            show = counted[decisions]
            if query.outcome and query.window and show.any():
                path = self.windows[query.window]
                values = path.returns[subset, j]
                if query.outcome == "positive":
                    condition = values > 0
                elif query.outcome == "negative":
                    condition = values < 0
                elif query.outcome == "flat":
                    condition = values == 0
                else:
                    condition = getattr(path, query.outcome)[subset, j]
                show[present] &= condition
            picks = np.flatnonzero(show)
            start = max(0, query.offset - total)
            total += len(picks)
            for k in picks[start:start + query.limit - len(rows)]:
                rows.append(self._row(
                    symbols[k], by_code.get(symbols[k]), j, _STATUSES[decisions[k]], query.window,
                ))
        return AuditTracePage(total=total, offset=query.offset, truncated=total > len(rows), rows=rows)
