"""跨股票池共用同一份逐日市场环境。只依赖当日及更早的交易截面。"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from kan.core.returns import change_pct, rolling_returns
from kan.data import ohlc_history
from kan.data.index_history import benchmark_closes, benchmark_series
from kan.domain.programs import MarketInput, MarketPoint, SourcePlan


def market_history(market: dict[str, MarketInput]) -> int:
    return max((_history(m) for m in market.values()), default=0)


def _history(m: MarketInput) -> int:
    if not m.benchmark:
        return 0
    return m.window if m.field in {"return_pct", "volatility_pct"} else m.window - 1


def _ranges(market: dict[str, MarketInput], points: list[date], size: int) -> dict[str, list[date]]:
    return {
        code: points[-(size + max(_history(m) for m in market.values() if m.benchmark == code)):]
        for code in dict.fromkeys(m.benchmark for m in market.values() if m.benchmark)
    }


def market_plan(market: dict[str, MarketInput], points: list[date], size: int) -> list[SourcePlan]:
    sources = []
    for code, dates in _ranges(market, points, size).items():
        for api, series in benchmark_series(code, dates).items():
            sources.append(SourcePlan(
                source=f"market/{api}/{code}", first_date=dates[0], last_date=dates[-1],
                sessions=len(dates), missing_dates=[dates[j] for j in np.flatnonzero(~np.isfinite(series))],
            ))
    return sources


def _breadth(day: date) -> dict[str, float]:
    td = day.strftime("%Y%m%d")
    path = ohlc_history._facts_path(td)
    if not path.exists():
        return {}
    try:
        frame = pd.read_parquet(path)
    except (ValueError, OSError) as exc:
        raise ValueError(f"市场环境截面 {day} 无法读取") from exc
    if (not {"ts_code", "trade_date", "pct_chg", "amount"}.issubset(frame)
            or frame.ts_code.duplicated().any() or not frame.trade_date.astype(str).eq(td).all()):
        raise ValueError(f"市场环境截面 {day} 缺字段、重复或日期不符")
    changes = pd.to_numeric(frame.pct_chg, errors="coerce")
    valid = np.isfinite(changes)
    returns = changes[valid]
    if returns.empty:
        return {"valid_count": 0, "missing_count": len(frame), "down_count": 0}
    amount = pd.to_numeric(frame.loc[valid, "amount"], errors="coerce")
    return {
        "advance_pct": float((returns > 0).sum() * 100 / len(returns)),
        "decline_pct": float((returns < 0).sum() * 100 / len(returns)),
        "median_pct": float(returns.median()),
        "valid_count": float(len(returns)),
        "missing_count": len(frame) - len(returns),
        "down_count": float((returns < 0).sum()),
        "amount_yi": float(amount.sum() / 100_000) if np.isfinite(amount).all() else np.nan,
    }


def _series(prices: pd.Series, item: MarketInput) -> np.ndarray:
    n = item.window
    if item.field == "return_pct":
        close = prices.to_numpy(dtype=float)
        return rolling_returns(close, np.isfinite(close), n)
    if item.field == "ma_gap_pct":
        v = change_pct(prices, prices.rolling(n).mean())
    elif item.field == "drawdown_pct":
        v = change_pct(prices, prices.rolling(n).max())
    else:
        v = change_pct(prices, prices.shift()).rolling(n).std()
    return v.to_numpy(dtype=float)


def load_market(
    market: dict[str, MarketInput], points: list[date], size: int, count: int, *, sync: bool,
) -> tuple[dict[str, np.ndarray], list[MarketPoint]]:
    if not market:
        return {}, []
    size = min(size, len(points))
    indexes = {
        code: pd.Series(benchmark_closes(code, dates, sync=sync))
        for code, dates in _ranges(market, points, size).items()
    }
    breadth = [_breadth(day) for day in points[-size:]] if any(not m.benchmark for m in market.values()) else []
    columns: dict[str, np.ndarray] = {}
    for alias, item in market.items():
        series = np.full(len(points), np.nan)
        if item.benchmark:
            series[-size:] = _series(indexes[item.benchmark], item)[-size:]
        else:
            series[-size:] = [v.get(item.field, np.nan) for v in breadth]
        columns[alias] = series
    rows = [
        MarketPoint(
            date=points[j],
            values={name: float(x[j]) if np.isfinite(x[j]) else None for name, x in columns.items()},
            breadth_basis="全市场 daily.pct_chg，含 ST，缺失按日线与因子并集统计" if breadth else None,
            declining_stocks=int(breadth[j]["down_count"]) if breadth and "down_count" in breadth[j] else None,
            missing_stocks=int(breadth[j]["missing_count"]) if breadth and "missing_count" in breadth[j] else None,
            valid_stocks=int(breadth[j]["valid_count"]) if breadth and "valid_count" in breadth[j] else None,
        )
        for j in range(-size, 0)
    ]
    return {k: np.broadcast_to(v, (count, len(points))) for k, v in columns.items()}, rows
