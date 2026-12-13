"""把同一轮逐日计算投影为明细、独立对照和分组统计。此处不访问数据源。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from kan import __version__
from kan.core.event_paths import EventPath, PathAccumulator, PathOptions, PathSummary, event_path
from kan.core.event_samples import daily_timeline, detail_positions, group_key, select_events
from kan.core.execution import ExecutionSimulator
from kan.core.forward_panel import ForwardPanel, forward_panel
from kan.core.trials import TrialStats
from kan.data.historical_scope import HistoricalScope
from kan.domain.execution import ExecutionPath, ExecutionSummary
from kan.domain.programs import (
    GroupReport,
    MarketPoint,
    ProgramCheck,
    ProgramResult,
    ProgramRow,
    ResearchProgram,
    ResearchReport,
    RuleReport,
)
from kan.domain.trials import Trial
from kan.service.audit_capture import AuditCapture


class _Sample:
    """同一条路径可以汇入多个分组；无路径的查询也保留入样数。"""

    def __init__(self, options: PathOptions | None, simulator: ExecutionSimulator | None):
        self.simulation = simulator.accumulator() if simulator else None
        self.events = 0
        self.stats = PathAccumulator(options) if options else None

    def executions(self) -> list[ExecutionSummary]:
        return self.simulation.summaries() if self.simulation else []

    def add(self, paths: list[EventPath], execution: list[ExecutionPath]) -> None:
        if self.simulation:
            self.simulation.add(execution)
        self.events += 1
        if self.stats:
            self.stats.add(paths)

    def summaries(self) -> list[PathSummary]:
        return self.stats.summaries() if self.stats else []


@dataclass
class _Results:
    total: _Sample
    common: _Sample | None = None
    groups: dict[tuple[int, str], _Sample] = field(default_factory=dict)
    rows: list[ProgramRow] = field(default_factory=list)


@dataclass(frozen=True)
class ProgramPanel:
    program: ResearchProgram
    members: list[tuple[str, str]]
    industries: list[str | None]
    excluded: int
    points: list[date]
    eligible: np.ndarray
    values: dict[str, np.ndarray]
    booleans: set[str]
    counts: dict[str, np.ndarray]
    index: np.ndarray | None
    history: HistoricalScope | None = None
    simulator: ExecutionSimulator | None = None
    path_prices: dict[str, np.ndarray] | None = None
    factors: np.ndarray | None = None
    market_context: list[MarketPoint] = field(default_factory=list)
    _forward: dict[int, ForwardPanel] = field(default_factory=dict, init=False, repr=False)

    def forward(self, window: int) -> ForwardPanel:
        if window not in self._forward:
            self._forward[window] = forward_panel(self, window)
        return self._forward[window]

    @property
    def active(self) -> np.ndarray | None:
        return self.history.active if self.history else None

    def _industry(self, i: int, j: int) -> str | None:
        return self.history.industries[i, j] if self.history else self.industries[i]

    def _values(self, i: int, j: int) -> dict[str, float | bool | None]:
        data: dict[str, float | bool | None] = {}
        for name in [*self.program.metrics, *self.program.inputs, *self.program.market, *self.program.rules]:
            x = self.values[name][i, j]
            data[name] = None if not np.isfinite(x) else bool(x) if name in self.booleans else float(x)
        return data

    def _row(self, i: int, j: int, paths: list[EventPath], execution: list[ExecutionPath] | None = None) -> ProgramRow:
        symbol, name = self.members[i]
        return ProgramRow(
            symbol=symbol, name=self.history.names[i, j] if self.history else name,
            industry=self._industry(i, j), date=self.points[j], execution=execution or [],
            close=self.values["close"][i, j], values=self._values(i, j), paths=paths,
            peer_counts={key: int(sizes[i, j]) for key, sizes in self.counts.items()},
        )

    def _explain(self, codes: list[str], matches: np.ndarray) -> list[ProgramCheck]:
        by_code = {symbol: i for i, (symbol, _) in enumerate(self.members)}
        checks = []
        for symbol in codes:
            i = by_code.get(symbol)
            if i is None or (self.history is not None and not self.history.active[i, -1]):
                checks.append(ProgramCheck(
                    symbol=symbol, name=None, industry=None, close=None, values={},
                    in_scope=False, matched=None, reason="不在本次研究范围内",
                ))
                continue
            close = self.values["close"][i, -1]
            state = matches[i, -1]
            name = self.members[i][1]
            reason = None
            if self.program.exclude_st and (not name.strip() or name == symbol):
                reason = "缺少当前上市简称"
            elif not np.isfinite(close):
                reason = "截止日缺少有效行情"
            elif not np.isfinite(state):
                reason = "条件未知，请核对指标窗口、缺失值和参照范围"
            elif state == 0:
                reason = "事件条件不成立"
            checks.append(ProgramCheck(
                symbol=symbol, name=name, industry=self.industries[i], in_scope=True,
                close=float(close) if np.isfinite(close) else None,
                values={**self._values(i, -1), **{
                    name: float(self.values[name][i, -1]) if np.isfinite(self.values[name][i, -1]) else None
                    for name in ("open", "high", "low", "close", "volume")
                }},
                peer_counts={key: int(sizes[i, -1]) for key, sizes in self.counts.items()},
                matched=bool(state) if np.isfinite(state) else None, reason=reason,
            ))
        return checks

    def _aggregate(
        self, matches: np.ndarray, selected: np.ndarray, *, main: bool = False,
        on_event: Callable[[ProgramRow], None] | None = None, trial: TrialStats | None = None,
    ) -> _Results:
        options = self.program.paths
        analysis = self.program.analysis if main else None
        group = analysis.breakdown if analysis else None
        result = _Results(total=_Sample(options, self.simulator))
        if analysis and analysis.common_windows:
            result.common = _Sample(options, self.simulator)
        page = detail_positions(selected, self.program.detail_offset, self.program.detail_limit) if main else set()
        if not options and not group and not on_event:
            result.rows = [self._row(i, j, []) for i, j in page]
            return result
        for i in range(len(self.members)):
            if not selected[i].any():
                continue
            if options:
                frame = pd.DataFrame(
                    {k: (self.path_prices or self.values)[k][i] for k in ("open", "high", "low", "close")}, index=self.points,
                )
                frame["valid"] = np.isfinite(self.values["close"][i])
                flags = [None if np.isnan(x) else bool(x) for x in matches[i]]
            for j in np.flatnonzero(selected[i]).tolist():
                paths = event_path(
                    frame, j, options, flags, benchmark=self.index,
                    price_divisor=float(self.factors[i, j]) if self.factors is not None else 1.0,
                ) if options else []
                execution = self.simulator.paths(i, j) if self.simulator else []
                result.total.add(paths, execution)
                if trial:
                    trial.add(j, paths, execution)
                if result.common and all(path.status == "complete" for path in paths):
                    result.common.add(paths, execution)
                if group:
                    key = group_key(group, self.points[j], self._industry(i, j), self.values, i, j)
                    if key not in result.groups:
                        result.groups[key] = _Sample(options, self.simulator)
                    result.groups[key].add(paths, execution)
                if on_event or (i, j) in page:
                    row = self._row(i, j, paths, execution)
                    if on_event:
                        on_event(row)
                    if (i, j) in page:
                        result.rows.append(row)
        return result

    def _compare(self, name: str, main: np.ndarray) -> RuleReport:
        matches = self.values[name]
        selected, coverage = select_events(matches, self.eligible, self.program, self.excluded, self.active,
                                           quoted=np.isfinite(self.values["close"]))
        current = matches[:, -1] == 1
        total = self._aggregate(matches, selected).total
        return RuleReport(
            name=name, coverage=coverage, overlap=int((current & (main[:, -1] == 1)).sum()),
            matched_codes=[self.members[i][0] for i in np.flatnonzero(current)],
            summaries=total.summaries(), execution=total.executions(),
        )

    def trial(
        self, matches: np.ndarray, baseline: np.ndarray | None, parameters: dict[str, int | float],
        *, main: bool = False, on_event: Callable[[ProgramRow], None] | None = None,
    ) -> tuple[Trial, np.ndarray, _Results]:
        selected, coverage = select_events(matches, self.eligible, self.program, self.excluded, self.active,
                                           quoted=np.isfinite(self.values["close"]))
        split = self.program.sweep.validation_start if self.program.sweep else None
        stats = TrialStats(self.points.index(split) if split else None)
        result = self._aggregate(matches, selected, main=main, on_event=on_event, trial=stats)
        return Trial(
            parameters=parameters, evaluated=coverage.evaluated, matched=coverage.matched, events=coverage.events,
            added_events=int((selected & ~baseline).sum()) if baseline is not None else 0,
            removed_events=int((baseline & ~selected).sum()) if baseline is not None else 0,
            windows=[stats.window(s) for s in result.total.summaries()],
        ), selected, result

    def report(
        self, matches: np.ndarray, warnings: list[str], on_event: Callable[[ProgramRow], None] | None,
        *, sampled: _Results | None = None, capture: AuditCapture | None = None,
    ) -> ProgramResult:
        selected, coverage = select_events(matches, self.eligible, self.program, self.excluded, self.active,
                                           quoted=np.isfinite(self.values["close"]))
        current = [self._row(int(i), -1, []) for i in np.flatnonzero(matches[:, -1] == 1)]
        if self.program.analysis_only:
            result = _Results(total=_Sample(None, None))
        else:
            result = sampled or self._aggregate(matches, selected, main=True, on_event=on_event)
        result.rows.sort(key=lambda item: (-item.date.toordinal(), item.symbol))
        report = None
        if analysis := self.program.analysis:
            report = ResearchReport(
                timeline=daily_timeline(
                    self.members, self.points, self.program.lookback_days, matches, selected, self.eligible, self.active,
                ) if analysis.timeline else [],
                timeline_names={
                    code: name for i, (code, name) in enumerate(self.members)
                    if name and name != code and (self.history is None or self.history.active[i, -1])
                } if analysis.timeline else {},
                comparisons=[self._compare(name, matches) for name in analysis.compare],
                groups=[GroupReport(name=label, events=group.events, summaries=group.summaries(), execution=group.executions())
                        for (_, label), group in sorted(result.groups.items())],
                common_summaries=result.common.summaries() if result.common else [],
                explanations=self._explain(analysis.explain, matches),
            )
            if analysis.audit:
                from kan.core.condition_audit import audit_conditions

                report.audit = audit_conditions(self, matches, analysis.audit, selected=selected)
            if analysis.profiles:
                from kan.core.profiles import build_profiles

                report.profiles = build_profiles(self, matches, analysis.profiles)
            if analysis.factors:
                from kan.core.factor_study import study_factors

                report.factors = study_factors(self, matches, analysis.factors, selected=selected)
            if analysis.similar:
                from kan.core.similar import similar_cases

                report.similar = similar_cases(self, matches, selected, analysis.similar)
            if analysis.segments:
                from kan.core.segments import study_segments

                report.segments = study_segments(self, matches, analysis.segments)
            if capture is not None and analysis.audit:
                capture.store(self, matches, selected, analysis.audit.rules)
        if coverage.historical_evaluated < coverage.historical_total:
            warnings.append("部分股票日条件未知，可能缺少行情、完整窗口或可用的对照数据。未知不计入未匹配。")
        if self.program.analysis_only:
            warnings.append("本次仅做专项分析，主事件仍按原规则采样，未生成主事件路径与明细。")
        elif coverage.events > len(result.rows):
            warnings.append(f"本页跳过 {min(coverage.events, self.program.detail_offset)} 条，"
                            f"列出 {len(result.rows)} 条事件，统计覆盖全部 {coverage.events} 条。")
        return ProgramResult(
            engine_version=__version__,
            program=self.program, as_of=self.points[-1], first_date=self.points[np.flatnonzero(self.eligible)[0]],
            scope_codes=[code for i, (code, _) in enumerate(self.members) if self.history is None or self.history.active[i, -1]],
            scope_daily={self.points[j].isoformat(): int(self.history.active[:, j].sum())
                         for j in range(max(len(self.points)-self.program.lookback_days, 0), len(self.points))} if self.history else {},
            coverage=coverage, current=current, events=result.rows, execution=result.total.executions(),
            summaries=result.total.summaries(), analysis=report, truncated=coverage.events > len(result.rows),
            warnings=warnings,
        )
