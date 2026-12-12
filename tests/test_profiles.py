"""用小型已知面板独立核对横向分母、动能来源、缺口和历史行业归属。"""
from datetime import date, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from kan.core.profiles import build_profiles
from kan.data.historical_scope import HistoricalScope
from kan.domain.profiles import ProfileOptions
from kan.domain.programs import ResearchProgram
from kan.service.program_report import ProgramPanel


def _panel(prices, *, industries=None, volume=None, opening=None, historical=None, factors=None):
    close = np.asarray(prices, dtype=float)
    count, length = close.shape
    members = [(f"{i+1:06d}", f"名称{i+1}") for i in range(count)]
    days = [date(2026, 3, 2) + timedelta(days=i) for i in range(length)]
    adjusted = {"close": close, "open": close if opening is None else np.asarray(opening, dtype=float)}
    values = {k: v if factors is None else v / factors for k, v in adjusted.items()}
    values["volume"] = np.ones(close.shape) if volume is None else np.asarray(volume, dtype=float)
    return ProgramPanel(
        program=ResearchProgram(event="close > 0", swing_reversal_pct=10),
        members=members, points=days, eligible=np.ones(length, dtype=bool),
        values=values, counts={}, booleans=set(), index=None,
        industries=industries or [None] * count, excluded=0, history=historical,
        path_prices=adjusted if factors is not None else None, factors=factors,
    )


@pytest.mark.parametrize("invalid", [
    {"windows": []}, {"windows": [True]}, {"windows": [0]}, {"windows": [253]},
    {"codes": ["abc123"]}, {"reference": "001"}, {"columns": [""]},
    {"details": 1}, {"limit": 0}, {"offset": -1},
])
def test_reject_invalid_options(invalid):
    with pytest.raises(ValidationError):
        ProfileOptions.model_validate(invalid)


def test_fields_and_input_order():
    options = ProfileOptions(
        codes=["000002", "000001", "000002"], reference="000003",
        columns=["量比", "open", "量比"], windows=[60, 5, 60],
    )
    assert options.codes == ["000002", "000001"]
    assert options.columns == ["量比", "open"]
    assert options.windows == [60, 5] and options.history == 120
    options.validate_fields(["open", "量比"])
    with pytest.raises(ValueError, match="量比"):
        options.validate_fields(["open"])


def test_peers_include_non_matches_and_respect_tied_ranks_before_paging():
    panel = _panel([
        [100, 90, 100, 110, 120],
        [100, 100, 100, 105, 120],
        [100, 110, 120, 110, 90],
        [100, 110, 120, 150, 180],
        [100, 110, 120, np.nan, 125],
    ], industries=["甲", "甲", "甲", "乙", None])
    panel.values["增量"] = np.full((5, 5), np.nan)
    panel.values["增量"][:, -1] = [10, 5, 3, 10, np.nan]
    flags = np.zeros((5, 5))
    flags[1, -1] = 1
    flags[4, -1] = np.nan
    options = ProfileOptions(
        codes=["000002", "000001", "000006", "000004"], offset=1, limit=2,
        reference="000003", windows=[2], columns=["增量"], industries=True, details=False,
    )
    report = build_profiles(panel, flags, options)
    assert report.total == 5 and report.matched == 1 and report.selected == 4 and report.truncated
    assert report.scope.evaluated == 4 and report.unclassified == 1
    first, outside = report.rows
    assert first.symbol == "000001" and first.matched is False
    assert outside.symbol == "000006" and not outside.in_scope and outside.matched is None
    assert not outside.columns and not outside.windows
    assert report.reference.symbol == "000003" and report.reference.matched is False
    field = first.columns["增量"]
    assert field.reference_delta == 7
    assert field.scope.count == 4 and field.scope.rank == 1 and field.scope.median_delta == 2.5
    assert field.scope.percentile == pytest.approx(100 * 2.5 / 3)
    assert field.industry.percentile == 100
    period = first.windows[0]
    assert period.return_pct == 20 and period.previous_return_pct == 0 and period.change_pp == 20
    assert period.reference_pp == 45 and period.path is None and period.swings is None
    assert period.scope.count == 4 and period.scope.rank == 2 and period.scope.percentile == 50
    assert period.industry.count == 3 and period.industry.rank == 1 and period.industry.percentile == 75
    assert period.industry.median_delta == 0
    assert period.start_date == panel.points[2] and period.previous_start_date == panel.points[0]
    assert report.scope.windows[0].max_gain_share_pct == pytest.approx(100 * 50 / 90)
    assert period.industry.paired == 3 and period.industry.percentile_change_pp == 50
    by_name = {group.industry: group for group in report.industries}
    industry = by_name["甲"]
    assert industry.total == 3 and industry.matched == 1
    assert industry.windows[0].paired == 3 and industry.windows[0].became_positive == 2
    assert industry.windows[0].ceased_positive == 1
    assert industry.windows[0].breadth_delta_pp == pytest.approx(100 / 3)
    assert by_name["乙"].windows[0].relative_pp == 30
    default = build_profiles(panel, flags, ProfileOptions(windows=[2]))
    assert [row.symbol for row in default.rows] == ["000002"]
    assert default.rows[0].windows[0].scope == period.scope
    assert not default.industries and default.reference is None


@pytest.mark.parametrize("paths", [
    [[1, 1.1, 1.21], [3, 3.3, 3.63], [10, 11, 12.1]],
    [[1, 0.9, 0.81], [3, 2.7, 2.43], [10, 9, 8.1]],
])
def test_identical_returns_at_different_scales_have_no_artificial_rank_movement(paths):
    panel = _panel(paths, industries=["甲"] * 3)
    panel.values["差额"] = np.array([[0, 0, v] for v in (1, 1 + 1e-13, 1 + 1e-8)])
    report = build_profiles(panel, np.ones((3, 3)), ProfileOptions(
        windows=[1], reference="000001", columns=["差额"], details=False,
    ))
    for row in report.rows:
        period = row.windows[0]
        assert period.reference_pp == period.change_pp == 0
        for position in (period.scope, period.industry):
            assert position.rank == 1 and position.percentile == 50
            assert position.percentile_change_pp == position.median_delta == 0
    assert [row.columns["差额"].scope.rank for row in report.rows] == [2, 2, 1]
    assert [row.columns["差额"].scope.percentile for row in report.rows] == [25, 25, 100]


def test_recovery_volume_and_return_segments_use_adjusted_prices():
    panel = _panel(
        [[100, 120, 90, 120, 100]], opening=[[100, 110, 120, 95, 120]],
        volume=[[20, 10, 20, 30, 20]], factors=np.asarray([[1, 1, 2, 2, 2]]),
    )
    item = build_profiles(
        panel, np.ones((1, 5)), ProfileOptions(windows=[4], swings=True, reference="000002"),
    )
    assert item.reference.in_scope is False
    row = item.rows[0]
    assert row.close == 50
    period = row.windows[0]
    assert period.return_pct == 0 and period.reference_pp is None
    assert period.scope.count == 1 and period.scope.rank == 1
    assert period.scope.median_delta is None and period.scope.percentile is None
    assert period.industry is None
    path = period.path
    assert path.max_drawdown_pct == -25 and path.end_drawdown_pct == pytest.approx(-100/6)
    assert path.peak_date == panel.points[1] and path.trough_date == panel.points[2]
    assert path.recovery_days == 1 and path.recovery_date == panel.points[3]
    assert path.best_day_pct == pytest.approx(100/3) and path.without_best_pct == pytest.approx(-25)
    assert path.best_date == panel.points[3] and path.efficiency == 0
    assert path.up_days == path.down_days == 2
    assert path.volatility_pct == pytest.approx(np.std([20, -25, 100/3, -100/6], ddof=1))
    assert path.overnight_pct == pytest.approx((1.1 * 95/90 - 1)*100)
    assert (1 + path.overnight_pct / 100) * (1 + path.intraday_pct / 100) == pytest.approx(1)
    assert path.volume_percentile == 50 and path.volume_days == 4
    assert path.volume_ratio == 1 and path.up_down_volume_ratio == 1
    swing = period.swings
    assert len(swing.completed) == 2
    assert swing.completed[0].return_pct == -25
    assert swing.completed[0].end_date == panel.points[2]
    assert swing.completed[0].confirmed_at == panel.points[3]
    assert swing.start_confirmed and swing.direction == -1
    assert swing.current.start_date == panel.points[3] and swing.current.return_pct == pytest.approx(-100/6)
    assert swing.current.confirmed_at is None and swing.current_extreme_date == panel.points[4]


@pytest.mark.parametrize(("closes", "daily"), [
    ([3.0, 3.3, 3.63], 10.0),
    ([1.0, 0.9, 0.81], -10.0),
])
def test_same_daily_changes_retain_first_date_and_exclude_that_day(closes, daily):
    panel = _panel([closes])
    report = build_profiles(panel, np.ones((1, 3)), ProfileOptions(windows=[2]))
    path = report.rows[0].windows[0].path
    assert path.best_date == panel.points[1]
    assert path.best_day_pct == pytest.approx(daily)
    assert path.without_best_pct == pytest.approx(daily)


def test_tied_drawdowns_keep_first_peak_trough_and_recovery_despite_roundoff():
    panel = _panel([
        [1, 0.9, 1.1, 0.99, 1.1],
        [1, 1 + 1e-14, 0.9, 0.95, 1],
        [1, 0.9, 1.1, 0.989, 1.1],
        [1, 1, 1 - 1e-14, 1, 1 - 1e-14],
    ])
    rows = build_profiles(panel, np.ones((4, 5)), ProfileOptions(windows=[4])).rows
    tied, peak, deeper, flat = [r.windows[0].path for r in rows]
    assert tied.max_drawdown_pct == pytest.approx(-10)
    assert [tied.peak_date, tied.trough_date, tied.recovery_date] == panel.points[:3]
    assert [peak.peak_date, peak.trough_date, peak.recovery_date] == [panel.points[i] for i in (0, 2, 4)]
    assert [deeper.peak_date, deeper.trough_date, deeper.recovery_date] == panel.points[2:]
    assert flat.max_drawdown_pct == flat.end_drawdown_pct == 0
    assert flat.peak_date is flat.trough_date is flat.recovery_date is None
    assert flat.best_date == panel.points[1]
    assert flat.up_days == flat.down_days == flat.best_day_pct == flat.without_best_pct == flat.efficiency == 0


def test_missing_and_flat_stay_distinct():
    panel = _panel([
        [10, 10, 10, 10, 10],
        [10, np.nan, 20, 19, 18],
        [10, 10, 10, np.nan, 10],
    ], volume=[[0, 0, 0, 0, 0], [1, 1, 1, np.nan, 1], [1, 1, 1, 1, 1]])
    flags = np.ones((3, 5))
    report = build_profiles(panel, flags, ProfileOptions(windows=[2, 1, 5], swings=True))
    flat, decline, gap = report.rows
    price = flat.windows[0].path
    assert price.efficiency == 0 and price.peak_date is None and price.trough_date is None
    assert price.max_drawdown_pct == 0 and price.volume_ratio is None and price.volume_percentile == 50
    assert flat.windows[0].swings.direction == 0 and not flat.windows[0].swings.current
    assert flat.windows[1].path.volatility_pct is None and flat.windows[1].path.without_best_pct is None
    assert flat.windows[2].start_date is None and flat.windows[2].path is None
    down = decline.windows[0]
    assert down.previous_return_pct is None and down.return_pct == -10
    assert down.path.recovery_date is None and down.path.trough_date == panel.points[-1]
    assert down.path.volume_days == 1 and down.path.up_down_volume_ratio is None
    assert down.path.volume_ratio is None and down.path.volume_percentile is None
    assert gap.windows[0].missing_date == panel.points[-2] and gap.windows[0].return_pct is None
    assert gap.windows[0].path is gap.windows[0].swings is None
    assert gap.windows[0].scope.count == 2 and gap.windows[0].scope.rank is None
    assert report.scope.windows[0].paired == 1 and report.scope.windows[0].max_gain_share_pct is None
    assert report.scope.windows[2].positive_pct is None


def test_historical_industry_changes_do_not_create_spurious_breadth():
    active = np.ones((4, 5), dtype=bool)
    active[2, :3] = False
    active[3, -1] = False
    industries = np.full(active.shape, "甲", dtype=object)
    industries[1, :3] = "乙"
    codes = [f"{i+1:06d}" for i in range(4)]
    history = HistoricalScope(codes, active, np.full(active.shape, "样本", dtype=object), industries, 0, [])
    panel = _panel([
        [10, 10, 10, 10, 11],
        [10, 10, 9, 9, 8],
        [8, 8, 8, 8, 9],
        [6, 6, 6, 8, 9],
    ], industries=industries[:, -1].tolist(), historical=history)
    flags = np.where(active, 1, np.nan)
    report = build_profiles(panel, flags, ProfileOptions(codes=codes, windows=[2], industries=True))
    assert report.basis == "historical" and report.total == report.matched == 3
    assert not report.rows[3].in_scope
    assert report.scope.windows[0].paired == 2
    assert report.rows[1].windows[0].scope.percentile_change_pp == 0
    assert report.rows[1].windows[0].industry.percentile_change_pp is None
    assert report.rows[2].windows[0].scope.percentile_change_pp is None
    period = report.industries[0].windows[0]
    assert period.paired == 1 and period.breadth_delta_pp == 100
    assert period.positive == 2 and period.available == 3


def test_program_preflights_window_and_reuses_one_read_for_profiles(monkeypatch):
    import pandas as pd

    from kan.service import market_study as study
    from kan.service import programs

    days = [date(2026, 3, n) for n in (2, 3, 4, 5, 6)]
    codes = ["000001", "000002", "000003"]
    data = {codes[0]: [100, 102, 110, 111, 121], codes[1]: [20, 19, 18, 17, 15], codes[2]: [10] * 5}
    calls = []

    def reader(members, sessions):
        calls.append((members, sessions))

        def frame(code):
            series = data[code]
            return study.prepare_history(pd.DataFrame({
                "date": days, "close": series, "high": series, "low": series, "open": series,
            }), sessions)

        return frame

    monkeypatch.setattr(study, "resolve_market_calendar", lambda *_args, **_kwargs: (days, days[-1]))
    monkeypatch.setattr(study, "cached_history_reader", reader)
    monkeypatch.setattr(programs, "_trend_scope", lambda _: (
        [(code, "样本") for code in codes], dict.fromkeys(codes, "甲"), [], 0,
    ))
    program = ResearchProgram(
        lookback_days=1, sample_policy="every", event="上行",
        rules={"变化": "close - lag(close, 1)", "上行": "变化 > 0"},
        analysis={"only": True, "profiles": {
            "codes": [codes[1], codes[0]], "reference": codes[0],
            "windows": [2], "columns": ["变化"], "limit": 1,
        }},
    )
    plan = programs.plan_program(program)
    assert not calls and plan.sources[0].sessions == 5 and plan.sample_days == 1
    output = programs.run_program(program)
    assert calls == [(codes, days)]
    assert output.coverage.historical_total == 3 and output.coverage.events == 1
    assert output.analysis.profiles.rows[0].columns["变化"].reference_delta == -12
    period = output.analysis.profiles.reference.windows[0]
    assert period.change_pp == 0 and period.scope.percentile == 100
    assert output.analysis.profiles.rows[0].matched is False
    response = programs.program_output(output, report="profiles")
    assert list(response["analysis"]) == ["profiles"]
    assert response["analysis"]["profiles"] == output.analysis.profiles.model_dump(mode="json")
    counts = programs.program_output(output, counts_only=True)
    assert "rows" not in counts["analysis"]["profiles"] and "reference" not in counts["analysis"]["profiles"]
    assert all(code not in str(counts) for code in codes)
    with pytest.raises(ValueError, match="上行"):
        ResearchProgram.model_validate({
            **program.model_dump(), "analysis": {"profiles": {"columns": ["上行"]}},
        })
