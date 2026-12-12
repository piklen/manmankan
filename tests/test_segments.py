"""按当日范围计分组，交叉成员、未知身份与跨期缺口分别校验。"""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from kan.core.segments import study_segments
from kan.data.historical_scope import HistoricalScope
from kan.domain.programs import MarketPoint, ResearchProgram
from kan.domain.segments import SegmentOptions
from kan.service.program_report import ProgramPanel

DAYS = [date(2026, 3, j) for j in (2, 3, 4, 5)]
MEMBER = {"code": "000001", "start": DAYS[0]}
LIST = {"source": "研究名册", "members": [MEMBER]}


@pytest.mark.parametrize("invalid", [
    {"groups": {}}, {"groups": {" ": LIST}}, {"groups": {"甲": {"rule": "a", **LIST}}},
    {"groups": {"甲": {"members": [MEMBER]}}},
    {"groups": {"甲": {"source": "  ", "members": [MEMBER]}}},
    {"groups": {"甲": {"source": "材料", "members": [MEMBER, MEMBER]}}},
    {"groups": {"甲": {"source": "材料", "members": [dict(MEMBER, start=DAYS[1], end=DAYS[0])]}}},
    {"window": 121}, {"window": False}, {"daily": 1},
])
def test_group_dates_and_rules_are_explicit(invalid):
    with pytest.raises(ValidationError):
        SegmentOptions.model_validate({"groups": {"甲": LIST}, **invalid})


def test_a_group_must_reference_a_boolean_step_and_a_named_market_input():
    args = {"event": "close > 0", "rules": {"数值": "close + 1", "有量": "volume > 0"}}
    with pytest.raises(ValidationError, match="布尔步骤"):
        ResearchProgram(**args, analysis={"segments": {"groups": {"甲": {"rule": "数值"}}}})
    with pytest.raises(ValidationError, match="market"):
        ResearchProgram(**args, analysis={"segments": {"groups": {"甲": {"rule": "有量"}}, "market": ["数值"]}})
    request = ResearchProgram(**args, market={"环境": {"field": "advance_pct"}}, analysis={
        "only": True, "segments": {"groups": {"甲": {"rule": "有量"}}, "market": ["环境", "环境"]},
    })
    assert request.analysis.segments.market == ["环境"]


def _historical_sample():
    codes = [f"{i:06d}" for i in range(1, 6)]
    prices = np.array([
        [100, 110, 99, 99], [100, 90, 99, 108.9], [100, 100, 100, 90],
        [100, 100, np.nan, 110], [100, 100, 100, 120],
    ])
    active = np.ones_like(prices, dtype=bool)
    active[2, -1] = False
    active[3, :-1] = False
    history = HistoricalScope(codes, active, np.full(prices.shape, "名称"), np.full(prices.shape, "业"), 0, [])
    rules = np.ones_like(prices)
    rules[1, -1] = 0
    rules[3, -1] = np.nan
    market = np.tile([4., 3., 2., 1.], (5, 1))
    market[0, :] = np.nan
    factors = np.ones_like(prices)
    factors[:, -1] = 2
    panel = ProgramPanel(
        program=ResearchProgram(event="close > 0", rules={"类别": "volume > 0"}, lookback_days=3),
        members=[(code, "名称") for code in codes], industries=["业"] * 5, excluded=0,
        history=history, points=DAYS, path_prices={"close": prices}, factors=factors,
        values={"close": prices / factors, "类别": rules, "环境": market, "常数": np.ones_like(prices)},
        market_context=[
            MarketPoint(date=day, values={"环境": value, "常数": 1}, valid_stocks=12)
            for day, value in zip(DAYS, [4, 3, 2, 1], strict=True)
        ],
        eligible=np.array([False, True, False, True]), booleans={"类别"}, counts={}, index=None,
    )
    matches = np.ones_like(prices)
    matches[0, -1] = 0
    matches[3, -1] = np.nan
    return panel, matches


def test_overlapping_rosters_calendar_known_intersection_and_paired_breadth():
    panel, matches = _historical_sample()
    options = SegmentOptions(
        groups={"名册": {"source": "研究名册", "members": [
            MEMBER, {"code": "000002", "start": DAYS[2]},
            {"code": "000003", "start": DAYS[0]}, {"code": "000004", "start": DAYS[3]},
            {"code": "000006", "start": DAYS[3]}, {"code": "000007", "start": date(2026, 3, 6)},
        ]}, "风格": {"rule": "类别"}}, daily=True, overlaps=True, market=["环境", "常数"],
    )
    before = matches.copy()
    report = study_segments(panel, matches, options)
    np.testing.assert_equal(before, matches)
    assert report.basis == "historical" and report.days == 3
    assert report.scope.total == 4 and report.scope.available == 3
    assert report.scope.median_return_pct == pytest.approx(10) and report.scope.matched == 2
    first, second, cutoff = report.daily
    assert first.groups["名册"].total == 2 and first.groups["名册"].breadth_delta_pp is None
    assert second.eligible is False and second.groups["名册"].paired == 2
    assert second.groups["名册"].ceased_positive == 1 and second.groups["名册"].breadth_delta_pp == -50
    roster, style = report.groups
    last = roster.latest
    assert last == cutoff.groups["名册"]
    assert last.total == 3 and last.outside == 2 and last.unknown == 0
    assert last.available == 2 and last.evaluated == 2 and last.matched == 1
    assert last.positive_pct == 50 and last.relative_pp == pytest.approx(-5)
    assert last.paired == 2 and last.breadth_delta_pp == 0 and last.max_gain_share_pct == 100
    assert roster.valid_days == 3 and roster.stronger_days == 1
    assert roster.mean_relative_pp == pytest.approx(0)
    assert roster.links[0].days == 3 and roster.links[0].relative_correlation == pytest.approx(1)
    assert roster.links[0].breadth_correlation == 0 and roster.links[1].relative_correlation is None
    assert style.source == "program.rules" and style.expression == "volume > 0"
    assert style.latest.unknown == 1 and style.latest.total == 2 and style.latest.outside == 0
    pair = report.overlaps[0]
    assert pair.known == 3 and pair.intersection == 1 and pair.union == 3
    assert pair.overlap_pct == pytest.approx(100 / 3)


def test_inclusive_periods_and_missing_history_are_never_bridged():
    panel, matches = _historical_sample()
    options = SegmentOptions(groups={"分段": {"source": "示例", "members": [
        dict(MEMBER, end=DAYS[1]), dict(MEMBER, start=DAYS[3]),
        {"code": "000004", "start": DAYS[2]},
    ]}}, window=3, daily=True, market=["环境"])
    report = study_segments(panel, matches, options)
    first, second, third = [day.groups["分段"] for day in report.daily]
    assert first.total == 1 and first.available == 0 and first.positive_pct is None
    assert second.total == 0 and second.outside == 1 and second.paired == 0
    assert third.total == 2 and third.available == 1 and third.median_return_pct == -1
    assert third.positive == 0 and third.positive_pct == 0 and third.max_gain_share_pct is None
    assert report.groups[0].links[0].days == 1 and report.groups[0].links[0].relative_correlation is None
    assert report.groups[0].valid_days == 1


def test_no_quotes_in_scope_does_not_mask_independent_market_series():
    panel, matches = _historical_sample()
    missing = np.full_like(matches, np.nan)
    panel = replace(
        panel, values=dict.fromkeys(panel.values, missing),
        market_context=[panel.market_context[3], panel.market_context[1]],
    )
    opts = SegmentOptions(groups={"风格": {"rule": "类别"}}, market=["环境"], daily=True)
    report = study_segments(panel, missing, opts)
    assert report.scope.available == 0 and report.groups[0].latest.total == 0
    assert report.market == {"环境": 1}
    assert [day.market["环境"] for day in report.daily] == [3, None, 1]
    assert report.groups[0].links[0].days == 0


def test_preflight_and_only_mode_do_not_change_original_sampling(monkeypatch):
    from kan.service import market_study as study
    from kan.service import programs

    calls = []
    codes = ["000001", "000002"]

    class History:
        def __init__(self, members, days, *, daily_factors):
            assert daily_factors
            calls.append((members, days))

        def get(self, code):
            close = [1, 2, 3, 4] if code == codes[0] else [4, 3, 2, 1]
            return pd.DataFrame({
                "date": DAYS, "close": close, "open": close, "high": close, "low": close,
                "adj_factor": 1.0,
            })

    monkeypatch.setattr(study, "resolve_market_calendar", lambda *a, **kw: (DAYS, DAYS[-1]))
    monkeypatch.setattr("kan.data.ohlc_history.CachedDailyHistory", History)
    monkeypatch.setattr(programs, "_trend_scope", lambda _: ([(code, "名称") for code in codes], {}, [], 0))
    request = ResearchProgram(
        lookback_days=2, sample_policy="every", event="close > 0", rules={"上行": "close > lag(close, 1)"},
        analysis={"only": True, "sample_dates": [DAYS[-1]], "segments": {
            "groups": {"试验": LIST, "上行组": {"rule": "上行"}}, "window": 2, "daily": True,
        }},
    )
    assert programs.plan_program(request).sources[0].sessions == 4
    assert calls == []
    result = programs.run_program(request)
    assert calls == [(codes, DAYS)]
    assert result.coverage.events == 2 and result.coverage.total == 2
    assert result.analysis.segments.first_date == DAYS[2] and result.first_date == DAYS[3]
    assert result.analysis.segments.daily[0].groups["试验"].median_return_pct == 200
    assert result.analysis.segments.groups[1].latest.median_return_pct == 100
    output = programs.program_output(result, report="segments")
    assert list(output["analysis"]) == ["segments"] and len(output["analysis"]["segments"]["daily"]) == 2
    compact = programs.program_output(result, report="segments", counts_only=True)
    assert "daily" not in compact["analysis"]["segments"] and "000001" not in str(compact)
