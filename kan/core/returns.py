"""已对齐市场交易日的区间变化；缺口保留，不压缩时间。"""

import numpy as np


def change_pct(end, base):
    """行情、基准和路径共用同一运算顺序，避免先除再减一的相消误差。"""
    return (end - base) * 100 / base


def rolling_returns(close: np.ndarray, valid: np.ndarray, window: int) -> np.ndarray:
    """输入已校验；N 次变化需要连续 N+1 根有效日线。"""
    result = np.full(len(close), np.nan)
    if len(close) <= window:
        return result
    missing = np.concatenate(([0], np.cumsum(~valid)))
    complete = missing[window + 1:] == missing[:-window - 1]
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        changes = change_pct(close[window:], close[:-window])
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


def rolling_return_ex_top(close: np.ndarray, window: int, count: int) -> np.ndarray:
    """剔除每个窗口内单日涨跌幅最高的 K 天，复合其余各天。"""
    result = np.full(len(close), np.nan)
    if len(close) <= window:
        return result
    prices = np.lib.stride_tricks.sliding_window_view(close, window + 1)
    changes = np.lib.stride_tricks.sliding_window_view(np.diff(close) / close[:-1], window)
    # 把被剔除的日期当作断点，只复合余下各段的端点比值。
    removed = np.sort(np.argpartition(changes, -count, axis=1)[:, -count:], axis=1)
    rows = np.arange(len(prices))[:, None]
    start = np.column_stack((prices[:, 0], prices[rows, removed + 1]))
    end = np.column_stack((prices[rows, removed], prices[:, -1]))
    gross_log = np.log1p((end - start) / start).sum(axis=1)
    result[window:] = np.where(np.isfinite(prices).all(axis=1), np.expm1(gross_log) * 100, np.nan)
    return result


def rolling_positive_segments(close: np.ndarray, valid: np.ndarray, window: int, count: int) -> np.ndarray:
    """用今日为锚点切分相邻区间；任一段内有缺口都无法计数。"""
    result = np.full(len(close), np.nan)
    span = window * count
    if len(close) <= span:
        return result
    prices = np.lib.stride_tricks.sliding_window_view(close, span + 1)[:, ::window]
    missing = np.concatenate(([0], np.cumsum(~valid)))
    complete = missing[span + 1:] == missing[:-span - 1]
    result[span:] = np.where(complete, np.sum(np.diff(prices, axis=1) > 0, axis=1), np.nan)
    return result


def rolling_max_drawdown(close: np.ndarray, window: int) -> np.ndarray:
    """每个窗口重新累计收盘高点，保留高点到随后低点的最大跌幅，缺收盘则未知。"""
    result = np.full(len(close), np.nan)
    if len(close) > window:
        prices = np.lib.stride_tricks.sliding_window_view(close, window + 1)
        peaks = np.maximum.accumulate(prices, axis=1)
        result[window:] = np.min((prices - peaks) / peaks, axis=1) * 100
    return result
