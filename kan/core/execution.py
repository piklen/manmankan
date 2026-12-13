"""事件后固定两端的历史成交模拟。只在事件入样后读取，不能作为筛选输入。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from math import isfinite

import numpy as np

from kan.core.returns import change_pct
from kan.core.swings import price_relation
from kan.data.execution import ExecutionFacts, load_execution_facts
from kan.domain.execution import ExecutionOptions, ExecutionPath, ExecutionSummary
from kan.domain.programs import ResearchProgram


@dataclass
class _Totals:
    complete: int = 0
    pending: int = 0
    positive: int = 0
    blocked: Counter[str] = field(default_factory=Counter)
    missing: Counter[str] = field(default_factory=Counter)
    missing_dates: set[date] = field(default_factory=set)
    gross: float = 0
    net: float = 0


class ExecutionAccumulator:
    """流式统计所有入样事件；毛、净、成本三个均值使用同一批完整路径。"""

    def __init__(self, windows: list[int]) -> None:
        self._totals = {n: _Totals() for n in windows}

    def add(self, paths: list[ExecutionPath]) -> None:
        for path in paths:
            total = self._totals[path.window]
            if path.status == "pending":
                total.pending += 1
            elif path.status == "complete":
                assert path.gross_pct is not None and path.net_pct is not None
                total.complete += 1
                total.positive += int(path.net_pct > 0)
                total.gross += path.gross_pct
                total.net += path.net_pct
            else:
                assert path.reason is not None
                counter = total.blocked if path.status == "blocked" else total.missing
                counter[path.reason] += 1
                if path.status == "missing":
                    day = path.entry_date if path.reason.startswith("entry_") else path.exit_date
                    if day:
                        total.missing_dates.add(day)

    def summaries(self) -> list[ExecutionSummary]:
        results = []
        for window, values in self._totals.items():
            n = values.complete
            blocked, missing = values.blocked.total(), values.missing.total()
            results.append(ExecutionSummary(
                window=window, total=n + blocked + values.pending + missing,
                complete=n, blocked=blocked, pending=values.pending, missing=missing,
                missing_dates=sorted(values.missing_dates), blocked_reasons=dict(values.blocked), missing_reasons=dict(values.missing),
                mean_gross_pct=values.gross / n if n else None,
                mean_net_pct=values.net / n if n else None,
                mean_cost_pct=(values.gross - values.net) / n if n else None,
                positive_ratio_pct=100 * values.positive / n if n else None,
            ))
        return results


@dataclass
class ExecutionSimulator:
    options: ExecutionOptions
    windows: list[int]
    points: list[date]
    facts: ExecutionFacts
    adjusted: dict[str, np.ndarray] | None = None

    def accumulator(self) -> ExecutionAccumulator:
        return ExecutionAccumulator(self.windows)

    def paths(self, i: int, j: int) -> list[ExecutionPath]:
        return [self._path(i, j, n) for n in self.windows]

    def _path(self, i: int, j: int, n: int) -> ExecutionPath:
        start, end = j + 1, j + self.options.exit_offset(n)
        path = ExecutionPath(
            window=n, exit_at=self.options.exit_at, status="pending",
            entry_date=self.points[start] if start < len(self.points) else None,
        )
        if end >= len(self.points):
            return path
        path.exit_date = self.points[end]
        path.status = "blocked"
        # 同日开收盘变化保留在价格路径中；当日新取得的股票不做日内往返假设。
        if start == end:
            path.reason = "t_plus_one"
            return path

        opts, raw = self.options, self.facts
        shares = float(opts.shares)
        for k, side in ((start, "entry"), (end, "exit")):
            if raw.suspended[i, k] == 1:
                path.reason = side + "_suspension"
                return path
            if raw.volume[i, k] == 0:
                path.reason = side + "_no_volume"
                return path
            price = float(raw.opening[i, k] if k == start or opts.exit_at == "next_open" else raw.closing[i, k])
            upper, lower = raw.upper[i, k], raw.lower[i, k]
            if not isfinite(raw.suspended[i, k]):
                path.status, path.reason = "missing", side + "_suspension"
                return path
            if not all(isfinite(x) and x > 0 for x in (price, raw.volume[i, k], raw.factor[i, k])):
                path.status, path.reason = "missing", side + "_quote"
                return path
            if not (isfinite(upper) and isfinite(lower) and 0 < lower <= price <= upper and upper > lower):
                path.status, path.reason = "missing", side + "_limits"
                return path
            if k == start:
                path.entry_open = price
                if price == upper:
                    path.reason = "entry_upper_limit"
                    return path
            else:
                if opts.exit_at == "next_open":
                    path.exit_open = price
                else:
                    path.exit_close = price
                if price == lower:
                    path.reason = "exit_lower_limit"
                    return path
                # 因子比率只取两个端点。等价份额用于复权名义金额，不还原实际公司行动。
                shares *= float(raw.factor[i, end] / raw.factor[i, start])
                path.equivalent_exit_shares = shares
            # daily.vol 单位为手，乘 100 转股与百分数分母相消。
            if price_relation(shares, raw.volume[i, k] * opts.max_participation_pct) > 0:
                path.reason = side + "_participation"
                return path

        assert path.entry_open is not None
        initial = opts.shares * path.entry_open
        final = shares * price
        if self.adjusted is not None:
            # 只纳入真正持有的 N 场及退出端点，缺中间报价不推断持有期最低价。
            lows = self.adjusted["low"][i, start:j + n + 1]
            opening = self.adjusted["open"][i, start]
            if np.isfinite(lows).all() and isfinite(opening) and opening > 0:
                path.holding_low_pct = min(float(change_pct(lows.min(), opening)), float(change_pct(final, initial)))
        path.entry_commission = max(opts.min_commission, initial * opts.commission_bps / 10_000)
        path.exit_commission = max(opts.min_commission, final * opts.commission_bps / 10_000)
        path.transfer_fee = (initial + final) * opts.transfer_bps / 10_000
        path.slippage = (initial + final) * opts.slippage_bps / 10_000
        path.stamp_tax = final * opts.stamp_tax_bps / 10_000
        both = (opts.transfer_bps + opts.slippage_bps) / 10_000
        outlay = initial * (1 + both) + path.entry_commission
        proceeds = final * (1 - both) - path.exit_commission - path.stamp_tax
        path.gross_pct = change_pct(final, initial) if price_relation(final, initial) else 0.0
        path.net_pct = change_pct(proceeds, outlay) if price_relation(proceeds, outlay) else 0.0
        path.cost_pct = path.gross_pct - path.net_pct
        path.status = "complete"
        return path


def build_execution(
    program: ResearchProgram, codes: list[str], points: list[date],
    values: dict[str, np.ndarray], *, sync: bool,
) -> ExecutionSimulator:
    if program.execution is None or program.paths is None:
        raise ValueError("成交模拟需要 execution 和 paths.windows")
    return ExecutionSimulator(
        program.execution, program.paths.windows, points,
        load_execution_facts(program, codes, points, sync=sync), values or None,
    )
