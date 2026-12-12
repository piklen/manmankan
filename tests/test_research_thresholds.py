"""阈值两侧必须与既有日线变化和横截面占比的运算顺序一致。"""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from kan.data import market_context, minute_history, research_inputs
from kan.domain.programs import MarketInput
from kan.domain.research_inputs import MinuteInput, PeriodInput


def test_breadth_uses_only_valid_members_and_hits_inclusive_boundary(tmp_path, monkeypatch):
    day = date(2026, 1, 5)
    monkeypatch.setattr(market_context.ohlc_history, "DATA_DIR", tmp_path)
    pd.DataFrame({
        "ts_code": [f"{i:06d}.SZ" for i in range(101)], "trade_date": "20260105",
        "pct_chg": [1] * 29 + [-1] * 29 + [0] * 42 + [None], "amount": 1,
    }).to_parquet(market_context.ohlc_history._facts_path("20260105"))
    result = market_context._breadth(day)
    assert result["advance_pct"] == result["decline_pct"] == 29
    assert result["valid_count"] == 100


@pytest.mark.parametrize(("end", "expected"), [(115, 15), (103, 3), (80, -20)])
def test_same_move_in_index_week_and_minutes_hits_the_same_threshold(end, expected):
    price = pd.Series([100, end], dtype=float)
    market = MarketInput(field="return_pct", benchmark="000300.SH", window=1)
    assert market_context._series(price, market)[1] == expected
    days = pd.bdate_range("2026-01-09", periods=7).date.tolist()
    weekly = PeriodInput(kind="period", period="week", field="return_pct")
    panel = {"close": np.array([[100] + [end] * 6], dtype=float)}
    assert research_inputs._period(weekly, days, panel)[0, -1] == expected
    minute = MinuteInput(kind="minute", start="09:30", end="09:35", field="return_pct")
    frame = pd.DataFrame([{"date": days[-1], "minute": 575, "open": 100, "close": end}])
    assert minute_history._aggregate(frame, minute, days)[-1] == expected


def test_market_windows_include_gaps_and_keep_exact_thresholds():
    def series(field, values):
        item = MarketInput(field=field, window=2, benchmark="000300.SH")
        return market_context._series(pd.Series(values, dtype=float), item)[-1]

    assert series("ma_gap_pct", [85, 115]) == 15
    assert series("drawdown_pct", [100, 80]) == -20
    assert series("volatility_pct", [100, 115, 115]) == pytest.approx(np.std([15, 0], ddof=1))
    for field in ("return_pct", "volatility_pct", "ma_gap_pct", "drawdown_pct"):
        assert np.isnan(series(field, [100, None, 115]))
