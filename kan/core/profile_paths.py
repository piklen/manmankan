"""单股完整收盘窗口的动能来源、量价和波段证据。"""

from datetime import date
from itertools import pairwise

import numpy as np

from kan.core.returns import change_pct
from kan.core.swings import RELATIVE_TOLERANCE, price_relation, scan_swings
from kan.domain.profiles import ProfileLeg, ProfilePath, ProfileSwings


def _compound(end: np.ndarray, start: np.ndarray) -> float | None:
    if not (np.isfinite(start) & np.isfinite(end) & (start > 0) & (end > 0)).all():
        return None
    with np.errstate(over="ignore"):
        result = np.expm1(np.log1p((end - start) / start).sum()) * 100
    return float(result) if np.isfinite(result) else None


def _first_extreme(values: np.ndarray, extreme: float) -> int:
    """同幅变化在不同复权价格尺度下有浮点尾差，并列时保留首次日期。"""
    return next(i for i, value in enumerate(values) if price_relation(value, extreme) == 0)


def price_path(days: list[date], close: np.ndarray, opening: np.ndarray, volume: np.ndarray) -> ProfilePath:
    """N 次变化用 N+1 个收盘，隔夜从前收至本日开盘，日内从本日开盘至收盘。"""
    n = len(close) - 1
    returns = change_pct(close[1:], close[:-1])
    movements = np.diff(close)
    flat = np.abs(movements) <= RELATIVE_TOLERANCE * np.maximum(close[1:], close[:-1])
    returns[flat] = movements[flat] = 0.0
    up, down = returns > 0, returns < 0
    best = _first_extreme(returns, returns.max())
    keep = ~flat & (np.arange(n) != best)
    distance = np.abs(movements).sum()
    # 首次达到最深回撤的谷底，以及之前最早达到对应峰值的一天。
    highs = np.maximum.accumulate(close)
    drawdowns = change_pct(close, highs)
    # 在价格尺度判定是否回到前高，避免把平盘尾差当成一次真实回撤。
    drawdowns[highs - close <= RELATIVE_TOLERANCE * highs] = 0.0
    trough = _first_extreme(drawdowns, drawdowns.min())
    peak = _first_extreme(close[:trough + 1], highs[trough])
    recovery = None
    if trough:
        recovery = next(
            (j for j in range(trough + 1, n + 1) if price_relation(close[j], highs[trough]) >= 0),
            None,
        )

    volumes = volume[1:]
    available = int(np.isfinite(volumes).sum())
    ratio = percentile = up_down = None
    if available == n:
        if np.isfinite(volume[0]) and volume[:-1].mean() > 0:
            ratio = float(volume[-1] / volume[:-1].mean())
        if n > 1:
            below = np.count_nonzero(volumes < volume[-1])
            equal = np.count_nonzero(volumes == volume[-1])
            percentile = float((below + (equal - 1) / 2) * 100 / (n - 1))
        if up.any() and down.any() and volumes[down].mean() > 0:
            up_down = float(volumes[up].mean() / volumes[down].mean())

    return ProfilePath(
        up_days=int(up.sum()), down_days=int(down.sum()),
        efficiency=float(abs(movements.sum()) / distance) if distance else 0.0,
        volatility_pct=float(returns.std(ddof=1)) if n > 1 else None,
        best_date=days[best + 1], best_day_pct=float(returns[best]),
        without_best_pct=_compound(close[1:][keep], close[:-1][keep]) if n > 1 else None,
        overnight_pct=_compound(opening[1:], close[:-1]), intraday_pct=_compound(close[1:], opening[1:]),
        max_drawdown_pct=float(drawdowns[trough]), end_drawdown_pct=float(drawdowns[-1]),
        peak_date=days[peak] if trough else None, trough_date=days[trough] if trough else None,
        recovery_date=days[recovery] if recovery else None,
        recovery_days=recovery - trough if recovery else None,
        volume_days=available, volume_ratio=ratio, volume_percentile=percentile, up_down_volume_ratio=up_down,
    )


def swing_legs(days: list[date], close: np.ndarray, reversal_pct: float) -> ProfileSwings:
    """已确认的两次转折之间才算完成一段。当前段按截止日收盘计幅，另列极值日期。"""
    scan = scan_swings(close, reversal_pct)

    def leg(start: int, end: int, confirmed: date | None) -> ProfileLeg:
        return ProfileLeg(
            start_date=days[start], end_date=days[end], days=end - start,
            return_pct=float(change_pct(close[end], close[start])), confirmed_at=confirmed,
        )

    return ProfileSwings(
        reversal_pct=reversal_pct, direction=scan.direction, structure=scan.structure,
        completed=[leg(a.index, b.index, days[b.confirmed_index]) for a, b in pairwise(scan.pivots)],
        current=leg(scan.start_index, len(close) - 1, None) if scan.direction else None,
        current_extreme_date=days[scan.extreme_index] if scan.direction else None,
        start_confirmed=bool(scan.pivots),
    )
