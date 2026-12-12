"""历史事件后的日线路径。只看已对齐交易日的连续有效片段，不推断日内顺序。"""

from __future__ import annotations

import datetime as dt
from array import array
from collections.abc import Iterable, Sequence
from math import isfinite
from typing import Annotated, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator

from kan.core.returns import change_pct
from kan.core.swings import price_relation


class _PathModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PathOptions(_PathModel):
    windows: list[Annotated[int, Field(strict=True, ge=1, le=120)]] = Field(
        min_length=1, max_length=8, description="观察事件收盘后的 N 个市场交易日，事件日为第 0 日",
    )
    drawdown_pct: float | None = Field(
        default=None, strict=True, gt=0, lt=100, description="相对含事件日在内的收盘峰值，输入正的回撤幅度（%）",
    )
    rise_pct: float | None = Field(
        default=None, strict=True, gt=0, description="相对事件收盘的上涨幅度（%），填正数",
    )
    fall_pct: float | None = Field(
        default=None, strict=True, gt=0, lt=100, description="相对事件收盘的下跌幅度（%），填正数",
    )

    @field_validator("windows")
    @classmethod
    def unique_windows(cls, windows: list[int]) -> list[int]:
        return list(dict.fromkeys(windows))


class PathPoint(_PathModel):
    day: int
    date: dt.date
    close: float
    return_pct: float = Field(description="相对事件收盘的变化（%），极值点用当日最高或最低价，其他点用收盘价")


class PathExtreme(PathPoint):
    price: float


class PathDrawdown(PathPoint):
    drawdown_pct: float = Field(description="相对此前收盘峰值的实际变化（%），为负数")
    peak_day: int
    peak_date: dt.date
    peak_close: float


class PricePath(_PathModel):
    """固定日期后的行情路径，不要求提供原有条件。"""

    window: int
    status: Literal["complete", "pending", "missing"]
    observed_days: int = Field(description="事件后到首个行情缺口、截止日或窗口末日的连续有效交易日数")
    end_date: dt.date | None = None
    missing_date: dt.date | None = None
    return_pct: float | None = None
    next_open_return_pct: float | None = Field(default=None, description="次日开盘至窗口末日收盘的变化（%）")
    gap_pct: float | None = Field(default=None, description="事件收盘至次日开盘的变化（%）")
    max_drawdown_pct: float | None = Field(default=None, le=0, description="含事件日的收盘峰值至随后收盘的最深回撤（%）")
    benchmark_return_pct: float | None = Field(default=None, description="事件日至窗口末日连续可用的基准收盘变化（%）")
    excess_pct: float | None = Field(default=None, description="同期收盘变化减去基准变化（百分点）")
    high: PathExtreme | None = None
    low: PathExtreme | None = None
    drawdown: PathDrawdown | None = None
    rise: PathPoint | None = None
    fall: PathPoint | None = None
    first_below: PathPoint | None = None
    recovery: PathPoint | None = None
    recovery_days: int | None = Field(default=None, description="首次收盘跌破事件收盘至首次收盘收复的交易日间隔")


class EventPath(PricePath):
    repeat: PathPoint | None = None
    repeat_known: bool = Field(description="可确认首次再次满足条件的日期，或完整窗口内确认未再满足")


class PathRate(_PathModel):
    count: int
    denominator: int
    ratio_pct: float | None
    median_days: float | None
    mean_days: float | None


class PathDistribution(_PathModel):
    count: int
    mean_pct: float | None
    median_pct: float | None
    p10_pct: float | None
    p90_pct: float | None
    positive_ratio_pct: float | None


class PricePathSummary(_PathModel):
    window: int
    total: int
    complete: int
    pending: int
    missing: int
    positive: int
    positive_ratio_pct: float | None
    mean_return_pct: float | None
    median_return_pct: float | None
    return_p10_pct: float | None
    return_p90_pct: float | None
    next_open: PathDistribution
    gap: PathDistribution
    max_drawdown: PathDistribution
    excess: PathDistribution
    mean_high_pct: float | None
    mean_low_pct: float | None
    drawdown: PathRate | None
    rise: PathRate | None
    fall: PathRate | None
    first_below: PathRate
    recovery: PathRate = Field(description="以完整且曾跌破事件收盘的样本为分母，天数自首次跌破算起")


class PathSummary(PricePathSummary):
    repeat: PathRate = Field(description="以完整且首次重现可判断的样本为分母")


def event_path(
    frame: pd.DataFrame, index: int, options: PathOptions, matches: Sequence[bool | None],
    *, benchmark: np.ndarray | None = None, price_divisor: float = 1.0,
) -> list[EventPath]:
    """事件收盘为第 0 日。各窗口共用一次向前扫描，等高、等低均保留首次。

    frame 由调用方按市场日历对齐并截断到观察截止日。首次触发可提前确认，
    区间收益和极值只有在窗口完整时才成立。基准与次日开盘各自核对可用性，
    缺失时不改变该证券的收盘路径。benchmark 必须与 frame 的市场交易日逐行对齐。
    """
    if len(frame) != len(matches) or not 0 <= index < len(frame):
        raise ValueError("事件位置和逐日条件必须与交易日序列对齐")
    if benchmark is not None and benchmark.shape != (len(frame),):
        raise ValueError("基准收盘必须与事件交易日序列逐日对齐")
    # 内部累计价格的比例计算不依赖基准日。展示时以事件日的因子换回可比较的价格。
    if not isfinite(price_divisor) or price_divisor <= 0:
        raise ValueError("事件日复权因子无效")
    dates = frame.index
    closes = frame["close"].to_numpy()
    highs = frame["high"].to_numpy()
    lows = frame["low"].to_numpy()
    valid = frame["valid"].to_numpy()
    if not valid[index] or not isfinite(closes[index]) or closes[index] <= 0:
        raise ValueError("事件日需要有效的收盘价")
    base = float(closes[index])
    next_open = None
    if "open" in frame and index + 1 < len(frame):
        opening = frame["open"].iat[index + 1]
        if pd.notna(opening) and isfinite(opening) and opening > 0:
            next_open = float(opening)
    benchmark_base = None
    if benchmark is not None and isfinite(benchmark[index]) and benchmark[index] > 0:
        benchmark_base = float(benchmark[index])

    def extreme(day: int, price: float) -> PathExtreme:
        pos = index + day
        return PathExtreme(
            day=day, date=dates[pos], price=price / price_divisor, close=closes[pos] / price_divisor,
            return_pct=change_pct(price, base),
        )

    observed = peak_day = high_day = low_day = 0
    peak = base
    max_drawdown = 0.0
    high, low = float("-inf"), float("inf")
    rise = fall = below = recovery = repeat = drawdown = None
    unknown_match = False
    gap = None
    paths: dict[int, EventPath] = {}
    for window in sorted(options.windows):
        until = min(window, len(frame) - index - 1)
        while observed < until and gap is None:
            day = observed + 1
            pos = index + day
            if not valid[pos]:
                gap = dates[pos]
                break
            close, hi, lo = float(closes[pos]), float(highs[pos]), float(lows[pos])
            if not (isfinite(hi) and 0 < lo <= close <= hi):
                gap = dates[pos]
                break
            observed = day
            if (benchmark is not None and benchmark_base is not None
                    and (not isfinite(benchmark[pos]) or benchmark[pos] <= 0)):
                benchmark_base = None
            if hi > high:
                high, high_day = hi, day
            if lo < low:
                low, low_day = lo, day
            change = change_pct(close, base)
            if close > peak:
                peak, peak_day = close, day
            drop = change_pct(close, peak)
            max_drawdown = min(max_drawdown, drop)
            if (options.drawdown_pct is not None and drawdown is None
                    and price_relation(-drop, options.drawdown_pct) >= 0):
                drawdown = PathDrawdown(
                    day=day, date=dates[pos], close=close / price_divisor, return_pct=change,
                    drawdown_pct=drop, peak_day=peak_day, peak_date=dates[index + peak_day],
                    peak_close=peak / price_divisor,
                )
            # 同一日可同时满足多个收盘条件。日内高低价不参与首次触发判断。
            up = rise is None and options.rise_pct is not None and price_relation(change, options.rise_pct) >= 0
            down = fall is None and options.fall_pct is not None and price_relation(-change, options.fall_pct) >= 0
            breach = below is None and price_relation(close, base) < 0
            recovered = below is not None and recovery is None and price_relation(close, base) >= 0
            again = False
            if repeat is None and not unknown_match:
                match = matches[pos]
                unknown_match = match is None
                again = bool(match)
            if up or down or breach or recovered or again:
                point = PathPoint(day=day, date=dates[pos], close=close / price_divisor, return_pct=change)
                if up:
                    rise = point
                if down:
                    fall = point
                if breach:
                    below = point
                if recovered:
                    recovery = point
                if again:
                    repeat = point

        complete = observed == window
        stock_return = gap_pct = open_return = index_return = excess = None
        if complete:
            end = float(closes[index + window])
            stock_return = change_pct(end, base)
            if next_open is not None:
                gap_pct = change_pct(next_open, base)
                open_return = change_pct(end, next_open)
            if benchmark is not None and benchmark_base is not None:
                index_return = change_pct(float(benchmark[index + window]), benchmark_base)
                # 不同价格尺度的相同涨幅可能留下浮点尾差，不能计作正超额。
                excess = stock_return - index_return if price_relation(stock_return, index_return) else 0.0
        paths[window] = EventPath(
            window=window, status="complete" if complete else "missing" if gap is not None else "pending",
            observed_days=observed, missing_date=gap,
            end_date=dates[index + window] if complete else None,
            return_pct=stock_return, next_open_return_pct=open_return, gap_pct=gap_pct,
            max_drawdown_pct=max_drawdown if complete else None,
            benchmark_return_pct=index_return, excess_pct=excess,
            high=extreme(high_day, high) if complete else None,
            low=extreme(low_day, low) if complete else None,
            drawdown=drawdown, rise=rise, fall=fall, first_below=below, recovery=recovery,
            recovery_days=recovery.day - below.day if recovery and below else None,
            repeat=repeat, repeat_known=repeat is not None or (complete and not unknown_match),
        )
    return [paths[window] for window in options.windows]


def _rate(days: array[int], denominator: int) -> PathRate:
    values = np.frombuffer(days, dtype=np.uint8)
    return PathRate(
        count=len(days), denominator=denominator,
        ratio_pct=len(days) * 100 / denominator if denominator else None,
        median_days=float(np.median(values)) if days else None,
        mean_days=float(values.mean()) if days else None,
    )


def _distribution(samples: array[float]) -> PathDistribution:
    if not samples:
        return PathDistribution(
            count=0, mean_pct=None, median_pct=None, p10_pct=None, p90_pct=None,
            positive_ratio_pct=None,
        )
    values = np.frombuffer(samples, dtype=np.float64)
    p10, median, p90 = np.percentile(values, (10, 50, 90))
    return PathDistribution(
        count=len(values), mean_pct=float(values.mean()), median_pct=median, p10_pct=p10, p90_pct=p90,
        positive_ratio_pct=np.count_nonzero(values > 0) * 100 / len(values),
    )


class _WindowStats:
    """为精确分位数保留连续数值数组，不持有逐股行情及路径对象。"""

    def __init__(self) -> None:
        self.pending = self.missing = self.positive = self.repeat_known = 0
        self.high_sum = self.low_sum = 0.0
        self.returns: array[float] = array("d")
        self.next_open: array[float] = array("d")
        self.gaps: array[float] = array("d")
        self.max_drawdowns: array[float] = array("d")
        self.excess: array[float] = array("d")
        self.days: dict[str, array[int]] = {
            key: array("B") for key in ("drawdown", "rise", "fall", "first_below", "recovery", "repeat")
        }

    def add(self, path: EventPath) -> None:
        # 提前触发和暂未触发的未完整样本都不入分母，避免只纳入前者。
        if path.status == "missing":
            self.missing += 1
            return
        if path.status == "pending":
            self.pending += 1
            return
        assert path.return_pct is not None and path.high is not None and path.low is not None
        self.returns.append(path.return_pct)
        if path.next_open_return_pct is not None:
            self.next_open.append(path.next_open_return_pct)
        if path.gap_pct is not None:
            self.gaps.append(path.gap_pct)
        if path.max_drawdown_pct is not None:
            self.max_drawdowns.append(path.max_drawdown_pct)
        if path.excess_pct is not None:
            self.excess.append(path.excess_pct)
        self.high_sum += path.high.return_pct
        self.low_sum += path.low.return_pct
        self.positive += path.return_pct > 0
        self.repeat_known += path.repeat_known
        for key in ("drawdown", "rise", "fall", "first_below", "repeat"):
            point = getattr(path, key)
            if point is not None:
                self.days[key].append(point.day)
        if path.recovery_days is not None:
            self.days["recovery"].append(path.recovery_days)

    def summary(self, window: int, options: PathOptions) -> PathSummary:
        returns = _distribution(self.returns)
        n = returns.count
        return PathSummary(
            window=window, total=n + self.pending + self.missing, complete=n,
            pending=self.pending, missing=self.missing, positive=self.positive,
            positive_ratio_pct=returns.positive_ratio_pct,
            mean_return_pct=returns.mean_pct, median_return_pct=returns.median_pct,
            return_p10_pct=returns.p10_pct, return_p90_pct=returns.p90_pct,
            next_open=_distribution(self.next_open), gap=_distribution(self.gaps),
            max_drawdown=_distribution(self.max_drawdowns), excess=_distribution(self.excess),
            mean_high_pct=self.high_sum / n if n else None,
            mean_low_pct=self.low_sum / n if n else None,
            drawdown=_rate(self.days["drawdown"], n) if options.drawdown_pct is not None else None,
            rise=_rate(self.days["rise"], n) if options.rise_pct is not None else None,
            fall=_rate(self.days["fall"], n) if options.fall_pct is not None else None,
            first_below=_rate(self.days["first_below"], n),
            recovery=_rate(self.days["recovery"], len(self.days["first_below"])),
            repeat=_rate(self.days["repeat"], self.repeat_known),
        )


class PathAccumulator:
    def __init__(self, options: PathOptions) -> None:
        self.options = options
        self._stats = {window: _WindowStats() for window in options.windows}

    def add(self, paths: Iterable[EventPath]) -> None:
        for path in paths:
            self._stats[path.window].add(path)

    def summaries(self) -> list[PathSummary]:
        return [stats.summary(window, self.options) for window, stats in self._stats.items()]


def summarize_paths(paths: Iterable[EventPath], options: PathOptions) -> list[PathSummary]:
    accumulator = PathAccumulator(options)
    accumulator.add(paths)
    return accumulator.summaries()
