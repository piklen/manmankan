"""独立计算横截面和日期均值，核对并列、样本变化和验证区间的边界。"""
from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from kan.core.factor_study import study_factors
from kan.data.historical_scope import HistoricalScope
from kan.domain.factor_study import FactorOptions, FactorReport
from kan.domain.programs import ResearchProgram
from kan.service.program_report import ProgramPanel

DAYS = [date(2026, 12, n) for n in (3, 4, 7, 8, 9, 10, 11)]


def _panel(closes, fields, *, windows=(1,), policy="every", eligible=None):
    prices = np.asarray(closes, dtype=float).T
    n, days = prices.shape
    values = dict.fromkeys(("open", "high", "low", "close"), prices)
    for name, field in fields.items():
        values[name] = np.broadcast_to(np.asarray(field, dtype=float), (days, n)).T
    return ProgramPanel(
        program=ResearchProgram(
            event="close > 0", lookback_days=days, sample_policy=policy,
            paths={"windows": list(windows)}, detail_limit=1,
        ),
        points=DAYS[:days], members=[(str(i).zfill(6), f"样本{i}") for i in range(n)],
        industries=[None] * n, excluded=0, booleans=set(), counts={}, index=None,
        values=values, eligible=np.ones(days, dtype=bool) if eligible is None else np.array(eligible),
    )


def _report(panel, *, fields=("x",), matches=None, **kw):
    if matches is None:
        matches = np.where(np.isfinite(panel.values["close"]), 1.0, np.nan)
    opts = FactorOptions(fields=list(fields), daily=True, **kw)
    return study_factors(panel, matches, opts)


def test_ties_and_daily_equal_weight_even_if_sample_sizes_differ():
    # 第一天五名，第二天只入样三名。两日价格变化的横截面排序相反。
    panel = _panel(
        [[100] * 5, [98, 100, 102, 104, 106], [107.8, 100, 91.8, 104, 106]],
        {"x": [1, 1, 3, 4, 5], "y": [9, 9, 7, 6, 5]},
    )
    matches = np.ones((5, 3))
    matches[3:, 1] = 0
    report = _report(panel, matches=matches, fields=["x", "y"], buckets=2, pairs=True)
    result = report.results[0]
    assert (result.events, result.complete, result.pending, result.missing) == (13, 8, 5, 0)
    assert [d.assigned for d in report.daily if d.field == "x"] == [[2, 3], [2, 1], [2, 3]]
    assert report.daily[0].means_pct == pytest.approx([-1, 4])
    assert report.daily[2].means_pct == pytest.approx([5, -10])
    assert report.daily[4].means_pct == [None, None]
    low, high = result.buckets
    assert (low.assigned, low.complete, low.pending) == (6, 4, 2)
    assert high.mean_return_pct == pytest.approx(-3)
    assert high.positive_ratio_pct == 50 and low.positive_ratio_pct == 25
    assert result.spread_pp.mean == pytest.approx(-5)
    assert result.spread_pp.std == pytest.approx(np.std([5, -15], ddof=1))
    assert result.spread_pp.ir == pytest.approx(-5/result.spread_pp.std)
    assert result.spread_pp.positive_ratio_pct == 50
    x, y = pd.Series([1, 1, 3, 4, 5]), pd.Series([-2, 0, 2, 4, 6])
    assert report.daily[0].ic == pytest.approx(x.corr(y))
    assert report.daily[0].rank_ic == pytest.approx(x.rank().corr(y.rank()))
    assert result.ic.days == result.rank_ic.days == 2
    assert result.rank_ic.mean == pytest.approx(
        (x.rank().corr(y.rank()) + x[:3].rank().corr(pd.Series([3, 2, 1]))) / 2,
    )
    pair = report.correlations[0]
    assert pair.spearman.days == 3 and pair.spearman.mean == pytest.approx(-1)
    assert pair.pearson.std == 0 and pair.pearson.ir is None
    assert FactorReport.model_validate_json(report.model_dump_json()) == report


def test_group_assignments_do_not_look_ahead_and_missing_prices_are_not_zero():
    day = [100] * 6
    factors = {"x": [1, 2, 3, 4, 5, 6]}
    a = _panel([day, [np.nan, 95, 92, 101, 104, 104], day], factors, windows=[1, 2, 4])
    b = _panel([day, [95, 95, 92, 101, 104, 104], day], factors, windows=[1, 2, 4])
    one, two = (_report(p, buckets=3) for p in (a, b))
    assert all(row.assigned == [2, 2, 2] for row in one.daily[:3] + two.daily[:3])
    assert one.daily[0].counts == [1, 2, 2]
    assert one.daily[0].means_pct == pytest.approx([-5, -3.5, 4])
    assert (one.daily[1].missing, one.daily[1].pending, one.daily[1].complete) == (1, 0, 5)
    assert (one.daily[2].missing, one.daily[2].pending) == (1, 5)
    assert two.daily[2].pending == 6
    assert one.daily[1].ic is None and one.daily[1].rank_ic is None
    assert one.daily[0].rank_ic == pytest.approx(pd.Series([2, 3, 4, 5, 6]).corr(
        pd.Series([-5, -8, 1, 4, 4]).rank(),
    ))


def test_industry_and_log_size_controls_use_current_cross_section_not_future_members():
    raw = np.array([1, 3, 4, 9, 13, 10, 28, 54, 99, np.nan])
    cap = np.array([10, 20, 50, 40, 60, 90, 20, 0, 40, 50])
    p = _panel([[100]*10, [101, 102, 105, 99, 103, 107, 108, 110, 101, 104]], {"x": raw, "size": cap})
    labels = ["甲", "甲", "甲", "乙", "乙", "乙", "丙", "甲", None, None]
    history = HistoricalScope(
        codes=[c for c, _ in p.members], active=np.ones((10, 2), dtype=bool),
        names=np.full((10, 2), "样本"), industries=np.array([labels, ["甲"]*10], dtype=object).T,
        excluded_st=0, warnings=[],
    )
    report = _report(replace(p, history=history), industry_neutral=True, size_field="size", buckets=2)
    today, tomorrow = report.daily
    assert (today.events, today.missing_factor, today.missing_control, today.singleton, today.usable) == (10, 1, 2, 1, 6)
    assert (tomorrow.missing_control, tomorrow.singleton, tomorrow.usable) == (1, 0, 8)
    design = np.c_[np.ones(6), [0, 0, 0, 1, 1, 1], np.log(cap[:6])]
    residual = raw[:6] - design @ np.linalg.lstsq(design, raw[:6], rcond=None)[0]
    y = pd.Series([1, 2, 5, -1, 3, 7])
    assert today.ic == pytest.approx(pd.Series(residual).corr(y))
    assert today.rank_ic == pytest.approx(pd.Series(residual).rank().corr(y.rank()))
    assert today.means_pct == pytest.approx([y[residual < np.median(residual)].mean(), y[residual > np.median(residual)].mean()])


def test_flat_and_unavailable_controlled_factors_are_not_given_artificial_ranks():
    size = np.array([10, 20, 40, 80])
    panel = _panel(
        [[10]*4, [9, 11, 12, 13]],
        {"x": 2 * np.log(size) - 0.3, "size": size, "y": [3, 3, 3, 3]},
    )
    report = _report(panel, fields=["x", "y"], size_field="size", pairs=True)
    for result in report.results:
        assert result.constant == result.usable == 8 and result.complete == 4
        assert result.ic.days == result.rank_ic.days == 0
        assert result.spread_pp.mean is None
        assert all(not b.assigned and b.mean_return_pct is None for b in result.buckets)
    assert report.correlations[0].matched == 8 and report.correlations[0].pearson.days == 0
    missing = _report(panel, industry_neutral=True).results[0]
    assert missing.missing_control == 8 and not missing.usable


def test_factor_pair_ranks_on_common_samples_and_retains_small_sample_counts():
    panel = _panel([[1]*5, [3]*5], {"x": [4, 2, 3, 1, np.nan], "y": [3, 4, 7, np.nan, 5]})
    report = _report(panel, fields=["x", "y"], pairs=True)
    pair = report.correlations[0]
    assert pair.events == 10 and pair.matched == 6 and pair.spearman.days == 2
    assert pair.spearman.mean == pytest.approx(-0.5)
    small = _report(panel, fields=["x", "y"], min_members=5, pairs=True)
    assert small.correlations[0].spearman.days == 0
    assert small.results[0].too_few == 8 and small.results[0].missing_factor == 2


def test_validation_uses_market_calendar_even_when_sample_dates_are_sparse():
    panel = _panel(
        [[10]*3, [11, 12, 13], [9, 10, 13], [13, 12, 11], [14, 13, 10], [16, 12, 10], [17, 13, 12]],
        {"x": [1, 2, 3], "y": [1, 2, 3]}, windows=(1, 2),
        eligible=[True, False, True, True, False, True, False],
    )
    report = _report(panel, fields=["x", "y"], pairs=True, validation_start=DAYS[4])
    full, train, validation, long, early, late = report.results[:6]
    assert (full.dates, train.dates, validation.dates) == (4, 2, 1)
    assert full.crossing_complete == full.crossing == 3
    assert full.complete == train.complete + validation.complete + 3
    assert (long.crossing, early.dates, late.pending) == (6, 1, 3)
    assert (long.complete, early.complete, late.complete) == (9, 3, 0)
    assert validation.rank_ic.days == 1 and validation.rank_ic.std is validation.rank_ic.ir is None
    assert [p.dates for p in report.correlations] == [4, 3, 1]
    assert [d.period for d in report.daily if d.window == 1 and d.field == "x"] == [
        "train", "train", "crossing", "validation",
    ]


@pytest.mark.parametrize(("policy", "events"), [("first", 3), ("non_overlapping", 6), ("every", 12)])
def test_sample_policy_preserves_denominators_and_empty_days(policy, events):
    panel = _panel([[10]*3]*5, {"x": [1, 3, 2]}, policy=policy)
    matches = np.tile([1.0, 1, 0, 1, 1], (3, 1))
    report = _report(panel, matches=matches)
    result = report.results[0]
    assert result.events == events
    assert result.dates == 5 and report.daily[2].events == 0
    assert report.correlations == [] and result.ic.days == 0


@pytest.mark.parametrize("args", [
    {"fields": []}, {"fields": ["x", "x"]}, {"fields": ["x"]*33}, {"fields": ["x"], "daily": "false"},
    {"fields": ["x"], "buckets": True}, {"fields": ["x"], "min_members": 2},
    {"fields": ["x"], "buckets": 11}, {"fields": ["x"], "pairs": 1},
])
def test_bad_options_are_rejected(args):
    with pytest.raises(ValidationError):
        FactorOptions.model_validate(args)


def test_field_validation():
    FactorOptions(fields=["close", "x"], size_field="size").validate_fields({"x", "close"}, {"size"})
    with pytest.raises(ValueError, match="数值字段"):
        FactorOptions(fields=["bool"]).validate_fields({"close"}, set())
    with pytest.raises(ValueError, match="市值指标"):
        FactorOptions(fields=["x"], size_field="volume").validate_fields({"x", "volume"}, set())


@pytest.mark.parametrize(("options", "error"), [
    ({"fields": ["可观察"]}, "数值字段"),
    ({"fields": ["不存在"]}, "数值字段"),
    ({"fields": ["close"], "size_field": "volume"}, "市值指标"),
    ({"fields": ["close"], "validation_start": "2026-12-14"}, "不能晚于截止日"),
])
def test_program_checks_factor_references_before_loading(options, error):
    with pytest.raises(ValidationError, match=error):
        ResearchProgram.model_validate({
            "event": "可观察", "rules": {"可观察": "close > 0"}, "paths": {"windows": [1]},
            "as_of": DAYS[-1], "analysis": {"factors": options},
        })


def test_program_factor_report_runs_on_selected_events_and_projects_only_requested_tables(monkeypatch):
    from kan.service import market_study, programs

    panel = _panel([[10]*4, [10, 11, 12, 13], [9, 10, 10, 12]], {"volume": [2, 4, 5, 7]})
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda day, **_: (panel.points, panel.points[-1]))
    monkeypatch.setattr(programs, "_trend_scope", lambda _: (panel.members, {}, [], 0))
    monkeypatch.setattr(programs, "_load_panel", lambda *_: (panel.values, None))
    request = {
        "lookback_days": 3, "sample_policy": "every", "event": "close >= 10", "rules": {"成交": "volume"},
        "paths": {"windows": [1]}, "detail_limit": 1, "analysis": {
            "only": True, "sample_dates": [DAYS[0], DAYS[2]],
            "factors": {"fields": ["成交"], "buckets": 2, "daily": True, "validation_start": DAYS[1]},
        },
    }
    program = ResearchProgram.model_validate(request)
    result = programs.run_program(program)
    assert result.summaries == result.events == []
    assert result.coverage.events == 7
    factors = result.analysis.factors
    all_days, train, validation = factors.results
    assert (all_days.events, all_days.crossing_complete, train.events, validation.pending) == (7, 4, 0, 3)
    assert factors.daily[0].rank_ic == pytest.approx(1)
    assert [d.date for d in factors.daily] == [DAYS[0], DAYS[2]]
    report = programs.program_output(result, report="factors")
    assert report["analysis"] == {"factors": factors.model_dump(mode="json")}
    assert "current" not in report and "scope_codes" not in report
    for kwargs in ({"summary": True}, {"counts_only": True, "report": "factors"}, {"report": "analysis"}):
        stats = programs.program_output(result, **kwargs)["analysis"]["factors"]
        assert stats["results"] == report["analysis"]["factors"]["results"]
        assert "daily" not in stats
