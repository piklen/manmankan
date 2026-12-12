"""量价指标的首个可计算点、精确窗口、缺口与分母。"""
import numpy as np
import pandas as pd
import pytest

from kan.core.price_structure import calculate_structure


def _frame():
    return pd.DataFrame({
        "valid": True,
        "close": [100, 103, 102, 102, 111, 100],
        "high": [101, 105, 104, 105, 111, 115],
        "low": [95, 100, 98, 98, 107, 93],
        "volume": [1., 10., 35., 999., 100., 20.],
        "amount": np.array([9., 1., 4., 3., 8., 2.]) * 100_000,
    }, index=pd.bdate_range("2026-11-02", periods=6))


@pytest.mark.parametrize(("field", "window", "secondary", "bars", "expected"), [
    ("amount_yi", None, None, 1, 2),
    ("amount_mean_yi", 3, None, 3, 13 / 3),
    ("amount_peak_ratio", 3, None, 3, 8 / 3),
    ("up_down_volume_ratio", 3, None, 4, 100 / 20),
    ("prior_high_gap_pct", 3, None, 4, (100 / 111 - 1) * 100),
    ("high_distance_pct", 3, None, 3, (100 / 115 - 1) * 100),
    ("low_distance_pct", 3, None, 3, (100 / 93 - 1) * 100),
    ("higher_high_days", 3, None, 4, 3),
    ("higher_low_days", 3, None, 4, 1),
    ("range_pct", 3, None, 3, (115 / 93 - 1) * 100),
    ("volatility_pct", 3, None, 4, np.std([0, 111 / 102 - 1, 100 / 111 - 1], ddof=1) * 100),
    ("volume_mean_ratio", 3, 2, 5, ((999 + 100 + 20) / 3) / ((10 + 35) / 2)),
    ("amount_mean_ratio", 3, 2, 5, (13 / 3) / (5 / 2)),
    ("ma_gap_abs_pct", 3, 2, 3, (1 - (313 / 3) / (211 / 2)) * 100),
    ("ma_gap_abs_pct", 2, 3, 3, ((211 / 2) / (313 / 3) - 1) * 100),
])
def test_window_boundary_and_missing_sessions(field, window, secondary, bars, expected):
    frame = _frame()
    original = frame.copy()

    def calculate(data):
        return calculate_structure(data, field, window, secondary)

    result = calculate(frame)
    pd.testing.assert_frame_equal(frame, original)
    assert len(result) == len(frame)
    assert np.isnan(result[:bars - 1]).all()
    assert np.isfinite(result[bars - 1:]).all()
    assert result[-1] == pytest.approx(expected)
    assert calculate(frame.iloc[-bars:])[-1] == pytest.approx(expected)
    assert np.isnan(calculate(frame.iloc[len(frame) - bars + 1:])).all()
    # 窗口首日失效也必须判未知，窗口以前的缺口不影响结果。
    frame.loc[frame.index[-bars - 1], "valid"] = False
    assert calculate(frame)[-1] == pytest.approx(expected)
    frame.loc[frame.index[-bars], "valid"] = False
    assert np.isnan(calculate(frame)[-1])


def test_excluded_current_high_and_flat_days():
    frame = _frame()
    prior = calculate_structure(frame, "prior_high_gap_pct", 3, None)
    current = calculate_structure(frame, "high_distance_pct", 3, None)
    assert prior[-2] == pytest.approx((111 / 105 - 1) * 100)
    assert current[-2] == 0
    # 两个上涨日，一个下跌日，巨量平盘不计入任一均量。
    ratio = calculate_structure(frame, "up_down_volume_ratio", 4, None)
    assert ratio[-2] == pytest.approx(((10 + 100) / 2) / 35)
    frame["close"] = 100
    assert np.isnan(calculate_structure(frame, "up_down_volume_ratio", 3, None)).all()
    assert calculate_structure(frame, "volatility_pct", 3, None)[-1] == 0


def test_amount_and_volume_missing_values_and_zero_denominators():
    frame = _frame()
    assert np.isnan(calculate_structure(frame.drop(columns="amount"), "amount_yi", None, None)).all()
    frame["amount"] = [np.inf, -1., 0., 0., 1., np.nan]
    np.testing.assert_allclose(
        calculate_structure(frame, "amount_yi", None, None),
        [np.nan, np.nan, 0., 0., 0.00001, np.nan], equal_nan=True,
    )
    assert np.isnan(calculate_structure(frame, "amount_mean_yi", 2, None)[-1])
    assert np.isnan(calculate_structure(frame, "amount_peak_ratio", 3, None)[-2])
    assert calculate_structure(frame, "amount_peak_ratio", 2, None)[-2] == 2
    frame["volume"] = [np.nan, 0., 0., 50., 10., 0.]
    assert np.isnan(calculate_structure(frame, "up_down_volume_ratio", 3, None)[-1])
    assert np.isnan(calculate_structure(frame, "volume_mean_ratio", 3, 2)[-1])
    frame["volume"] = [np.nan, 25., 20., np.nan, 0., 10.]
    assert np.isnan(calculate_structure(frame, "up_down_volume_ratio", 3, None)[-1])
    frame["volume"] = [np.nan, 25., np.nan, 30., 0., 10.]
    assert calculate_structure(frame, "up_down_volume_ratio", 3, None)[-1] == 0
    assert np.isnan(calculate_structure(frame, "volume_mean_ratio", 3, 2)[-1])
    assert np.isfinite(calculate_structure(frame, "range_pct", 3, None)[-1])
