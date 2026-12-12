"""在已对齐交易日的日线上计算量价结构。窗口内有缺口时不跨日补值。"""

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from kan.core.returns import rolling_returns


def _ratio(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    return np.divide(
        numerator, denominator, out=np.full(len(numerator), np.nan), where=denominator > 0,
    )


def _up_down_ratio(close: np.ndarray, volume: np.ndarray, window: int) -> np.ndarray:
    # 首根仅提供昨收。平盘日仍须有完整行情，但不计入涨跌两组。
    changes = sliding_window_view(np.diff(close), window)
    samples = sliding_window_view(volume[1:], window)
    complete = np.isfinite(changes).all(axis=1) & np.isfinite(samples).all(axis=1)

    def average(mask: np.ndarray) -> np.ndarray:
        return _ratio(samples.sum(axis=1, where=mask), mask.sum(axis=1))

    ratio = _ratio(average(changes > 0), average(changes < 0))
    return np.where(complete, ratio, np.nan)


def calculate_structure(
    frame: pd.DataFrame, field: str, window: int | None, secondary: int | None,
) -> np.ndarray:
    """接受已校验的指标参数、同一复权基准的 OHLC 和原始千元成交额。"""
    valid = frame.valid.to_numpy(dtype=bool)
    result = np.full(len(valid), np.nan)

    def values(column: str) -> np.ndarray:
        data = frame[column].to_numpy(dtype=float, na_value=np.nan)
        return np.where(valid & np.isfinite(data) & (data >= 0), data, np.nan)

    if field.startswith("amount_") and "amount" not in frame:
        return result
    if field == "amount_yi":
        return values("amount") / 100_000

    assert window is not None
    if len(frame) < window:
        return result
    if field in {"volume_mean_ratio", "amount_mean_ratio"}:
        assert secondary is not None
        span = window + secondary
        if len(frame) >= span:
            samples = sliding_window_view(values("volume" if field == "volume_mean_ratio" else "amount"), span)
            result[span - 1:] = _ratio(
                samples[:, secondary:].mean(axis=1), samples[:, :secondary].mean(axis=1),
            )
    elif field == "ma_gap_abs_pct":
        assert secondary is not None
        # 与有符号的均线乖离共用 pandas 滚动均值口径，两条均线都以当日为终点。
        close = frame.close.where(frame.valid)
        first = close.rolling(window).mean()
        second = close.rolling(secondary).mean()
        result = ((first - second).abs() / second * 100).to_numpy()
    elif field in {"amount_mean_yi", "amount_peak_ratio"}:
        amounts = sliding_window_view(values("amount"), window)
        if field == "amount_mean_yi":
            result[window - 1:] = amounts.mean(axis=1) / 100_000
        else:
            result[window - 1:] = _ratio(amounts.max(axis=1), np.median(amounts, axis=1))
    elif field in {"high_distance_pct", "low_distance_pct", "range_pct", "prior_high_gap_pct"}:
        if field in {"range_pct", "low_distance_pct"}:
            base = sliding_window_view(values("low"), window).min(axis=1)
        else:
            base = sliding_window_view(values("high"), window).max(axis=1)
        if field == "range_pct":
            price = sliding_window_view(values("high"), window).max(axis=1)
        else:
            price = values("close")[window - 1:]
        if field == "prior_high_gap_pct":
            # 昨日之前的窗口（含昨日）与今日收盘配对，不能将今日最高价计入。
            result[window:] = (price[1:] - base[:-1]) / base[:-1] * 100
        else:
            result[window - 1:] = (price - base) / base * 100
    elif len(frame) > window:
        if field == "up_down_volume_ratio":
            result[window:] = _up_down_ratio(values("close"), values("volume"), window)
        elif field == "volatility_pct":
            changes = rolling_returns(values("close"), valid, 1)
            result[window:] = sliding_window_view(changes[1:], window).std(axis=1, ddof=1)
        elif field in {"higher_high_days", "higher_low_days"}:
            changes = np.diff(values("high" if field == "higher_high_days" else "low"))
            rising = np.where(np.isfinite(changes), changes > 0, np.nan)
            result[window:] = sliding_window_view(rising, window).sum(axis=1)
        else:
            raise ValueError(f"未知量价指标 {field}")
    return np.where(np.isfinite(result), result, np.nan)
