"""逐项比较相邻参数，按原日历分割拟合期、跨界路径与验证期。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import fmean

from kan.core.event_paths import EventPath, PathSummary
from kan.domain.execution import ExecutionPath
from kan.domain.trials import Sensitivity, Sweep, SweepResult, Trial, TrialWindow


@dataclass
class _Mean:
    count: int = 0
    total: float = 0

    def add(self, x: float) -> None:
        self.count += 1
        self.total += x

    @property
    def mean(self) -> float | None:
        return self.total / self.count if self.count else None


class TrialStats:
    def __init__(self, split: int | None):
        self.split = split
        self.means: dict[tuple[int, str], _Mean] = defaultdict(_Mean)

    def _period(self, j: int, n: int) -> str:
        if self.split is None or j + n < self.split:
            return "train"
        return "validation" if j >= self.split else "crossing"

    def add(self, j: int, paths: list[EventPath], execution: list[ExecutionPath]) -> None:
        for p in paths:
            if p.status == "complete" and p.return_pct is not None:
                self.means[p.window, self._period(j, p.window)].add(p.return_pct)
        for simulated in execution:
            if simulated.status == "complete" and simulated.net_pct is not None:
                self.means[simulated.window, "net"].add(simulated.net_pct)
                self.means[simulated.window, self._period(j, simulated.window + int(simulated.exit_at == "next_open")) + "_net"].add(simulated.net_pct)

    def window(self, summary: PathSummary) -> TrialWindow:
        n = summary.window
        train, test, net, train_net, test_net = (
            self.means[n, key] for key in ("train", "validation", "net", "train_net", "validation_net")
        )
        return TrialWindow(
            window=n, complete=summary.complete, missing=summary.missing, pending=summary.pending,
            mean_return_pct=summary.mean_return_pct, positive_ratio_pct=summary.positive_ratio_pct,
            train_count=train.count, train_mean_pct=train.mean, validation_count=test.count,
            validation_mean_pct=test.mean, crossing=self.means[n, "crossing"].count,
            net_count=net.count, mean_net_pct=net.mean, train_net_count=train_net.count,
            train_net_pct=train_net.mean, validation_net_count=test_net.count, validation_net_pct=test_net.mean,
        )


def sensitivity(sweep: Sweep, trials: list[Trial]) -> SweepResult:
    """其它参数相同时，只比较本轴数值排序后的相邻组合。缺样本的配对不参与平均。"""
    rows: list[Sensitivity] = []
    names = list(sweep.axes)
    lookup = {tuple(t.parameters[name] for name in names): t for t in trials}
    for k, name in enumerate(names):
        axis = sorted(sweep.axes[name])
        for w, ref in enumerate(trials[0].windows):
            full: list[float] = []
            validation: list[float] = []
            for key, trial in lookup.items():
                index = axis.index(key[k])
                if not index:
                    continue
                other = lookup[(*key[:k], axis[index - 1], *key[k+1:])].windows[w]
                current = trial.windows[w]
                if current.mean_return_pct is not None and other.mean_return_pct is not None:
                    full.append(abs(current.mean_return_pct - other.mean_return_pct))
                if current.validation_mean_pct is not None and other.validation_mean_pct is not None:
                    validation.append(abs(current.validation_mean_pct - other.validation_mean_pct))
            rows.append(Sensitivity(
                parameter=name, window=ref.window, pairs=len(full),
                mean_abs_change_pp=fmean(full) if full else None, max_abs_change_pp=max(full, default=None),
                validation_pairs=len(validation), validation_mean_abs_change_pp=fmean(validation) if validation else None,
            ))
    return SweepResult(validation_start=sweep.validation_start, trials=trials, sensitivity=rows)
