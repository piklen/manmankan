"""已对齐市场交易日的区间变化；缺口保留，不压缩时间。"""

import numpy as np


def rolling_returns(close: np.ndarray, valid: np.ndarray, window: int) -> np.ndarray:
    """输入已校验；N 次变化需要连续 N+1 根有效日线。"""
    result = np.full(len(close), np.nan)
    if len(close) <= window:
        return result
    missing = np.concatenate(([0], np.cumsum(~valid)))
    complete = missing[window + 1:] == missing[:-window - 1]
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        changes = (close[window:] / close[:-window] - 1) * 100
    result[window:] = np.where(complete & np.isfinite(changes), changes, np.nan)
    return result


def rolling_segment_returns(close: np.ndarray, valid: np.ndarray, window: int) -> np.ndarray:
    """每个截止日紧邻的三段 N 日涨跌幅（从早到晚）；各段分别核对完整性。"""
    latest = rolling_returns(close, valid, window)
    result = np.full((3, len(close)), np.nan)
    result[0, 2 * window:] = latest[:-2 * window]
    result[1, window:] = latest[:-window]
    result[2] = latest
    return result


def rolling_return_ex_top2(close: np.ndarray, window: int) -> np.ndarray:
    """按单日涨跌幅剔除最大的两天，涨跌均参与排名。缺行已由调用方标为 NaN。"""
    result = np.full(len(close), np.nan)
    if len(close) <= window:
        return result
    prices = np.lib.stride_tricks.sliding_window_view(close, window + 1)
    change = np.diff(close) / close[:-1]
    changes = np.lib.stride_tricks.sliding_window_view(change, window)
    # 剩下的收益最多分成三段。直接用各段端点复合，平价段或空段的收益恰为零。
    a, b = np.sort(np.argpartition(changes, -2, axis=1)[:, -2:], axis=1).T
    i = np.arange(len(prices))
    start = np.stack((prices[:, 0], prices[i, a + 1], prices[i, b + 1]))
    end = np.stack((prices[i, a], prices[i, b], prices[:, -1]))
    gross_log = np.log1p((end - start) / start).sum(axis=0)
    result[window:] = np.where(np.isfinite(prices).all(axis=1), np.expm1(gross_log) * 100, np.nan)
    return result


def rolling_max_drawdown(close: np.ndarray, window: int) -> np.ndarray:
    """每个窗口重新累计收盘高点，保留高点到随后低点的最大跌幅，缺收盘则未知。"""
    result = np.full(len(close), np.nan)
    if len(close) > window:
        prices = np.lib.stride_tricks.sliding_window_view(close, window + 1)
        peaks = np.maximum.accumulate(prices, axis=1)
        result[window:] = np.min((prices - peaks) / peaks, axis=1) * 100
    return result
