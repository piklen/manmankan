"""用同一面板核对多个研究模块所需的后续窗口，不生成逐事件路径对象。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from kan.core.returns import change_pct

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel


@dataclass(frozen=True)
class ForwardPanel:
    start: int
    returns: np.ndarray
    missing: np.ndarray
    pending: np.ndarray
    complete: np.ndarray


def forward_panel(panel: ProgramPanel, window: int) -> ForwardPanel:
    """列 0 对应回看期首日。预热日不能入样，不为它们分配窗口缓存。"""
    prices = panel.path_prices or panel.values
    start = max(0, len(panel.points) - panel.program.lookback_days)
    close, high, low = (prices[k][:, start:] for k in ("close", "high", "low"))
    valid = np.isfinite(panel.values["close"][:, start:]) & np.isfinite(close) & (close > 0)
    bad = ~(valid & np.isfinite(high) & (high >= close) & (close >= low) & (low > 0))
    gaps = np.cumsum(bad, axis=1, dtype=np.int32)
    ends = np.arange(close.shape[1]) + window
    missing = ~valid | (gaps[:, np.minimum(ends, close.shape[1] - 1)] != gaps)
    pending = ~missing & (ends >= close.shape[1])
    complete = ~(missing | pending)
    returns = np.full(close.shape, np.nan)
    if window < close.shape[1]:
        with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
            changes = change_pct(close[:, window:], close[:, :-window])
        returns[:, :-window] = np.where(complete[:, :-window], changes, np.nan)
    return ForwardPanel(start=start, returns=returns, missing=missing, pending=pending, complete=complete)
