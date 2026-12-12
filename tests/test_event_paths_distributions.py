"""合成路径核对不同基准、逐列分母与完整窗口的分位数。"""

import numpy as np
import pandas as pd
import pytest

from kan.core.event_paths import PathAccumulator, PathOptions, event_path, summarize_paths


def _frame(closes, opens=None):
    # 日内振幅特意大于收盘变化，不应被算入收盘回撤。
    prices = np.array(closes, dtype=float)
    frame = pd.DataFrame({
        "close": prices, "low": prices / 2, "high": prices * 2, "valid": np.isfinite(prices),
    }, index=pd.bdate_range("2026-01-05", periods=len(prices)).date)
    if opens is not None:
        frame["open"] = opens
    return frame


def test_next_open_and_peak_to_trough_are_anchored_to_the_event_and_window():
    options = PathOptions(windows=[4, 1, 2, 5], drawdown_pct=8)
    frame = _frame([300, 100, 120, 108, 150, 90], [300, 99, 110, None, 125, 90])
    benchmark = np.array([np.nan, 200, 210, 220, 198, 180])
    full, first, second, pending = event_path(frame, 1, options, [True] * len(frame), benchmark=benchmark)
    assert first.gap_pct == second.gap_pct == full.gap_pct == 10
    assert first.next_open_return_pct == pytest.approx(100 / 11)
    assert second.next_open_return_pct == pytest.approx(-20 / 11)
    assert full.next_open_return_pct == pytest.approx(-200 / 11)
    assert first.max_drawdown_pct == 0 and first.drawdown is None
    assert second.max_drawdown_pct == second.drawdown.drawdown_pct == -10
    assert full.drawdown.day == 2 and full.max_drawdown_pct == -40
    assert first.benchmark_return_pct == 5 and first.excess_pct == 15
    assert second.benchmark_return_pct == 10 and second.excess_pct == -2
    assert full.benchmark_return_pct == full.return_pct == -10 and full.excess_pct == 0
    assert pending.status == "pending"
    assert pending.gap_pct is pending.next_open_return_pct is pending.max_drawdown_pct is None
    assert pending.benchmark_return_pct is pending.excess_pct is None


@pytest.mark.parametrize("bad", [None, 0, -1, np.inf, np.nan, pd.NA])
def test_absent_or_invalid_next_open_only_affects_open_based_columns(bad):
    frame = _frame([100, 95, 100], [100, bad, 99] if bad is not None else None)
    path, = event_path(frame, 0, PathOptions(windows=[2]), [True] * 3, benchmark=np.array([200, 201, 220]))
    assert path.status == "complete" and path.return_pct == 0
    assert path.gap_pct is path.next_open_return_pct is None
    assert path.excess_pct == -10 and path.max_drawdown_pct == -5


@pytest.mark.parametrize(("position", "bad"), [(0, 0), (1, -1), (2, np.nan), (3, np.inf)])
def test_index_gap_only_invalidates_windows_that_reach_it(position, bad):
    frame = _frame([100, 101, 102, 103], [100, 102, 104, 105])
    index = np.array([100., 101., 102., 103.])
    index[position] = bad
    options = PathOptions(windows=[1, 2, 3])
    for path in event_path(frame, 0, options, [True] * 4, benchmark=index):
        assert path.status == "complete" and path.return_pct == path.window
        assert path.gap_pct == 2 and path.max_drawdown_pct == 0
        if path.window >= position:
            assert path.excess_pct is path.benchmark_return_pct is None
        else:
            assert path.excess_pct == 0 and path.benchmark_return_pct == path.return_pct


@pytest.mark.parametrize("misaligned", [np.ones(2), np.ones((3, 1))])
def test_index_cannot_be_shortened_or_shifted(misaligned):
    with pytest.raises(ValueError, match=r"基准.*对齐"):
        event_path(_frame([100, 105, 99]), 0, PathOptions(windows=[1]), [True] * 3, benchmark=misaligned)


def test_quantiles_and_independent_denominators_use_complete_windows_only():
    options = PathOptions(windows=[2])
    accumulator = PathAccumulator(options)
    samples = [
        ([100, 110, 120], 100, [100, 105, 110]),
        ([100, 100, 90], 90, [100, np.nan, 90]),
        ([100, 120, 100], None, [100, 100, 120]),
        ([100, 100, 110], 110, None),
        ([100, 125], 120, [100, 120]),
        ([100, None, 100], 125, [100, 120, 130]),
    ]
    empty, = accumulator.summaries()
    assert empty.return_p10_pct is empty.return_p90_pct is None
    for dist in (empty.next_open, empty.gap, empty.max_drawdown, empty.excess):
        assert dist.count == 0 and dist.positive_ratio_pct is None
        assert dist.mean_pct is dist.median_pct is dist.p10_pct is dist.p90_pct is None

    for closes, opening, index in samples:
        frame = _frame(closes, [100, opening, 100][:len(closes)])
        paths = event_path(frame, 0, options, [True] * len(closes),
                           benchmark=None if index is None else np.array(index))
        accumulator.add(paths)
    row, = accumulator.summaries()
    assert (row.total, row.complete, row.pending, row.missing) == (6, 4, 1, 1)
    assert row.positive == 2 and row.positive_ratio_pct == 50
    assert row.median_return_pct == row.mean_return_pct == 5
    assert row.return_p10_pct == pytest.approx(-7) and row.return_p90_pct == pytest.approx(17)
    assert row.next_open.count == row.gap.count == 3
    assert row.next_open.mean_pct == pytest.approx(20 / 3)
    assert row.next_open.positive_ratio_pct == pytest.approx(100 / 3)
    assert row.gap.mean_pct == row.gap.median_pct == 0
    assert row.gap.p10_pct == pytest.approx(-8) and row.gap.p90_pct == pytest.approx(8)
    assert row.max_drawdown.count == 4 and row.max_drawdown.positive_ratio_pct == 0
    assert row.max_drawdown.median_pct == -5 and row.max_drawdown.mean_pct == pytest.approx(-20 / 3)
    assert row.excess.count == 2 and row.excess.positive_ratio_pct == 50
    assert row.excess.mean_pct == row.excess.median_pct == -5
    assert row.excess.p10_pct == pytest.approx(-17) and row.excess.p90_pct == pytest.approx(7)


def test_single_flat_event_has_zero_percentiles_and_no_index_substitute():
    options = PathOptions(windows=[1])
    paths = event_path(_frame([100, 100], [100, 100]), 0, options, [True, False])
    row, = summarize_paths(iter(paths), options)
    assert row.return_p10_pct == row.return_p90_pct == 0
    assert row.excess.count == 0 and row.excess.positive_ratio_pct is None
    assert row.next_open.count == row.max_drawdown.count == 1
    assert row.next_open.mean_pct == row.gap.median_pct == row.max_drawdown.p90_pct == 0


def test_equal_percentage_changes_at_different_price_scales_are_not_positive_excess():
    options = PathOptions(windows=[1])
    baseline = np.array([10., 10.1])
    equal = event_path(_frame([100, 101]), 0, options, [True, False], benchmark=baseline)
    higher = event_path(_frame([100, 101.000001]), 0, options, [True, False], benchmark=baseline)
    assert equal[0].excess_pct == 0
    assert higher[0].excess_pct == pytest.approx(.000001)
    assert summarize_paths(equal + higher, options)[0].excess.positive_ratio_pct == 50
