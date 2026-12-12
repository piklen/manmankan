"""只用合成日线核对事件后的日期、收盘阈值、资料完整性和统计分母。"""

import math

import pandas as pd
import pytest
from pydantic import ValidationError

from kan.core.event_paths import (
    EventPath,
    PathAccumulator,
    PathOptions,
    PathRate,
    event_path,
    summarize_paths,
)


def _frame(closes, *, highs=None, lows=None):
    return pd.DataFrame({
        "close": closes, "high": highs or closes, "low": lows or closes,
        "valid": [value is not None for value in closes],
    }, index=pd.bdate_range("2026-01-09", periods=len(closes)).date)


@pytest.mark.parametrize("patch", [
    {"windows": []}, {"windows": [0]}, {"windows": [121]}, {"windows": [True]},
    {"windows": list(range(1, 10))}, {"drawdown_pct": -1}, {"drawdown_pct": 100},
    {"fall_pct": 100}, {"fall_pct": 0}, {"rise_pct": 0}, {"rise_pct": math.inf},
    {"drawdown_pct": math.nan}, {"rise_pct": True}, {"unknown": 1},
])
def test_invalid_options(patch):
    with pytest.raises(ValidationError):
        PathOptions.model_validate({"windows": [5], **patch})


def test_windows_share_a_scan_without_leaking_later_facts_or_guessing_intraday_order():
    options = PathOptions(windows=[5, 1, 3, 5], drawdown_pct=10, rise_pct=20, fall_pct=5)
    frame = _frame(
        [300, 100, 100, 120, 108, 95, 100, 800],
        highs=[300, 400, 130, 132, 132, 101, 115, 800],
        lows=[300, 1, 70, 110, 106, 90, 94, 800],
    )
    matches = [True, True, False, False, True, None, False, True]
    full, first, third = event_path(frame, 1, options, matches)
    assert [full.window, first.window, third.window] == [5, 1, 3]
    assert first.status == "complete" and first.observed_days == 1
    assert first.high.day == first.low.day == 1
    assert first.high.return_pct == 30 and first.low.return_pct == -30
    assert first.high.close == first.low.close == 100
    assert first.drawdown is first.rise is first.fall is first.first_below is None
    assert first.repeat_known and first.repeat is None

    assert third.end_date == frame.index[4] and third.return_pct == 8
    assert third.high.price == 132 and third.high.day == 2
    assert third.high.date == frame.index[3] and third.high.close == 120
    assert third.rise.day == 2 and third.rise.return_pct == 20
    assert third.drawdown.day == 3 and third.drawdown.date == frame.index[4]
    assert third.drawdown.peak_day == 2 and third.drawdown.peak_date == frame.index[3]
    assert third.drawdown.peak_close == 120 and third.drawdown.close == 108
    assert third.drawdown.drawdown_pct == -10 and third.drawdown.return_pct == 8
    assert third.fall is third.first_below is third.recovery is None
    assert full.repeat.day == 3 and full.repeat_known
    assert full.high == third.high and full.low == first.low
    assert full.drawdown == third.drawdown
    assert full.first_below.day == full.fall.day == 4 and full.fall.return_pct == -5
    assert full.recovery_days == 1 and full.recovery.day == 5
    assert full.recovery.date == frame.index[6] and full.return_pct == 0
    assert EventPath.model_validate_json(full.model_dump_json()) == full


def test_exact_decimal_threshold_and_recovery_from_a_later_breach():
    options = PathOptions(windows=[1, 5], drawdown_pct=1, rise_pct=1, fall_pct=1)
    frame = _frame([10, 10, 9.9, 9.6, 9.9, 10.1])
    early, full = event_path(frame, 0, options, [True] * 6)
    assert early.repeat.day == 1 and early.first_below is None
    assert full.drawdown.peak_day == 0 and full.drawdown.day == full.fall.day == 2
    assert full.drawdown.drawdown_pct == pytest.approx(-1)
    assert full.rise.day == full.recovery.day == 5
    assert full.recovery_days == 3 and full.recovery.date == frame.index[5]


def test_gap_stops_price_and_repeat_scan_before_expiry_but_keeps_confirmed_points():
    options = PathOptions(windows=[1, 3, 6], rise_pct=5, fall_pct=5)
    frame = _frame([100, 90, None, 120])
    one, gap, longer = event_path(frame, 0, options, [True, False, None, True])
    assert one.status == "complete" and one.high.return_pct == -10
    for path in (gap, longer):
        assert path.status == "missing" and path.observed_days == 1
        assert path.missing_date == frame.index[2]
        assert path.high is path.low is path.return_pct is path.end_date is None
        assert path.rise is path.recovery is path.repeat is None and not path.repeat_known
        assert path.fall.day == path.first_below.day == 1

    _, pending, _ = event_path(frame.iloc[:2], 0, options, [True, True])
    assert pending.status == "pending" and pending.missing_date is None
    assert pending.high is pending.low is pending.return_pct is None
    assert pending.repeat.day == 1 and pending.repeat_known
    last = event_path(frame, 3, options, [True] * 4)[0]
    assert last.status == "pending" and last.observed_days == 0 and not last.repeat_known


def test_summary_counts_complete_windows_and_separate_eligible_subsets():
    options = PathOptions(windows=[3, 1], drawdown_pct=5, rise_pct=5, fall_pct=5)
    accumulator = PathAccumulator(options)
    samples = [
        ([100, 90, 95, 100], [True, False, True, None]),
        ([100, 112, 100, 94], [True, None, True, False]),
        ([100, 105, 108, 110], [True, False, False, False]),
        ([100, 106], [True, True]),
        ([100, 90, None, 130], [True, True, None, False]),
    ]
    paths = []
    for prices, matches in samples:
        event = event_path(_frame(prices), 0, options, matches)
        paths.extend(event)
        accumulator.add(event)
    unknown = paths[2]
    assert unknown.status == "complete" and not unknown.repeat_known and unknown.repeat is None
    summary, single = accumulator.summaries()
    assert summarize_paths(iter(paths), options) == [summary, single]
    assert single.total == single.complete == 5 and single.positive == 3
    assert (summary.total, summary.complete, summary.pending, summary.missing) == (5, 3, 1, 1)
    assert summary.positive == 1 and summary.positive_ratio_pct == pytest.approx(100 / 3)
    assert summary.mean_return_pct == pytest.approx(4 / 3) and summary.median_return_pct == 0
    assert summary.mean_high_pct == pytest.approx(22 / 3)
    assert summary.mean_low_pct == pytest.approx(-11 / 3)
    assert summary.drawdown == PathRate(
        count=2, denominator=3, ratio_pct=200 / 3, median_days=1.5, mean_days=1.5,
    )
    assert summary.rise.count == 2 and summary.rise.median_days == 1
    assert summary.first_below == summary.fall and summary.fall.median_days == 2
    assert summary.recovery == summary.repeat == PathRate(
        count=1, denominator=2, ratio_pct=50, median_days=2, mean_days=2,
    )


def test_empty_samples_and_zero_hits_have_distinct_denominators():
    options = PathOptions(windows=[120, 1], rise_pct=250)
    empty = summarize_paths([], options)
    assert [row.window for row in empty] == [120, 1]
    for row in empty:
        assert row.total == row.complete == row.rise.denominator == 0
        assert row.mean_return_pct is row.positive_ratio_pct is row.rise.ratio_pct is None
        assert row.drawdown is row.fall is None
    pending, complete = summarize_paths(event_path(_frame([100, 101]), 0, options, [True, False]), options)
    assert pending.pending == 1 and pending.positive_ratio_pct is None
    assert complete.rise.denominator == 1 and complete.rise.ratio_pct == 0
    assert complete.rise.median_days is None
    assert complete.recovery.denominator == 0 and complete.recovery.ratio_pct is None


def test_invalid_baseline_or_unaligned_event_is_rejected():
    frame = _frame([100, None, 101])
    options = PathOptions(windows=[1])
    with pytest.raises(ValueError, match="收盘"):
        event_path(frame, 1, options, [True, None, False])
    with pytest.raises(ValueError, match="对齐"):
        event_path(frame, -1, options, [True, None, False])
    with pytest.raises(ValueError, match="对齐"):
        event_path(frame, 0, options, [True, False])
