"""自带数值序列只在声明的可见交易日出现，不受未来记录影响。"""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from kan.api import ResearchProgram, SeriesInput, plan_program, run_program
from kan.cli import app
from kan.data import ohlc_history
from kan.data.research_inputs import input_plan, load_inputs
from kan.mcp import server
from kan.service import market_study

DAYS = [date(2026, 12, d) for d in (7, 8, 9, 10, 11)]
A, B, C = "000001", "000002", "000003"


def point(code, day, value, observed=None):
    return {"symbol": code, "date": observed or day, "available_date": day, "value": value}


def series(rows):
    return {"kind": "series", "source": "本地样本第 1 版", "unit": "次", "rows": rows}


def query():
    return ResearchProgram.model_validate({
        "universe": "codes", "codes": [A, B, C], "as_of": DAYS[4], "lookback_days": 4, "sample_policy": "every",
        "event": "close > 0", "paths": {"windows": [1, 2]},
        "rules": {"前值": "lag(数量, 1)", "差值": "数量 - 另一组"},
        "inputs": {
            "数量": series([
                point(A, DAYS[1], 12, DAYS[0]), point(A, DAYS[3], 0), point(A, DAYS[4], None),
                point(B, DAYS[1], 8), point(B, DAYS[2], 7), point(C, DAYS[1], 3), point(C, DAYS[3], -1),
                point(C, date(2026, 12, 14), 99, DAYS[4]), point(B, date(2026, 12, 6), 88),
                point("000004", DAYS[3], 77),
            ]),
            "另一组": series([point(s, d, n) for n, s in enumerate([A, B, C]) for d in DAYS]),
        },
        "analysis": {"factors": {"fields": ["数量", "另一组"], "pairs": True, "daily": True}},
    })


@pytest.fixture
def prices(tmp_path, monkeypatch):
    monkeypatch.setattr(ohlc_history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda d, **_: (DAYS, d or DAYS[-1]))
    for j, day in enumerate(DAYS):
        td = day.strftime("%Y%m%d")
        frame = []
        for n, code in enumerate([A, B, C]):
            if code == B and day == DAYS[2]:
                continue
            px = 10 + (n + 1) * j
            frame.append({
                "ts_code": f"{code}.SZ", "trade_date": td, "open": px, "high": px, "low": px, "close": px,
                "adj_factor": 1, "vol": 50, "amount": 500,
            })
        pd.DataFrame(frame).to_parquet(ohlc_history._facts_path(td))


def test_exact_visibility_multiple_inputs_and_missing_values():
    panel = {"close": np.full((3, len(DAYS)), 1.0)}
    panel["close"][1, 2] = np.nan
    values, notes = load_inputs(query(), [C, B, A], DAYS, DAYS, panel, sync=True)
    np.testing.assert_allclose(values["数量"], [
        [np.nan, 3, np.nan, -1, np.nan],
        [np.nan, 8, np.nan, np.nan, np.nan],
        [np.nan, 12, np.nan, 0, np.nan],
    ], equal_nan=True)
    np.testing.assert_allclose(values["另一组"], [
        [2]*5, [1, 1, np.nan, 1, 1], [0]*5,
    ], equal_nan=True)
    assert any("9 个有日线" in message for message in notes)
    assert any("可见日" in message for message in notes)


def test_formula_history_plan_and_factor_coverage_share_the_declared_dates(prices):
    request = query()
    plan = plan_program(request)
    assert plan.formula_history == 1
    sources = {s.source: s for s in plan.sources}
    assert sources["series/数量"].missing_dates == [DAYS[0], DAYS[2], DAYS[3], DAYS[4]]
    assert sources["series/数量"].first_date == DAYS[0]
    assert sources["series/另一组"].missing_dates == []
    result = run_program(request)
    assert result.coverage.events == 11
    rows = {(r.symbol, r.date): r.values for r in result.events}
    assert rows[A, DAYS[1]]["数量"] == 12 and rows[A, DAYS[1]]["前值"] is None
    assert rows[A, DAYS[2]]["数量"] is None and rows[A, DAYS[2]]["前值"] == 12
    assert rows[A, DAYS[4]]["前值"] == 0 and rows[A, DAYS[4]]["差值"] is None
    assert rows[C, DAYS[3]]["差值"] == -3 and rows[C, DAYS[4]]["数量"] is None
    report = result.analysis.factors
    assert report.results[0].usable == 5 and report.results[0].missing_factor == 6
    assert report.correlations[0].matched == 5 and report.correlations[0].spearman.mean == -1
    assert result.program.inputs["数量"].source == "本地样本第 1 版"


def test_future_disclosure_cannot_change_prior_runs(prices):
    payload = query().model_dump(mode="json")
    payload["as_of"] = DAYS[2]
    payload["lookback_days"] = 2
    payload["event"] = "数量 > 0"
    request = ResearchProgram.model_validate(payload)
    original = run_program(request)
    for row in payload["inputs"]["数量"]["rows"]:
        if row["available_date"] > DAYS[2].isoformat():
            row["value"] = 123456
    revised = run_program(ResearchProgram.model_validate(payload))
    assert revised.events == original.events and revised.analysis == original.analysis
    assert original.coverage.events == 3
    assert all(event.date == DAYS[1] for event in original.events)


def test_preflight_uses_filtered_members_and_excludes_unneeded_history(monkeypatch):
    from kan.service import trend_search

    request = query()
    request.exclude_st = True
    monkeypatch.setattr(trend_search, "_trend_scope", lambda _: ([(A, "甲"), (C, "丙")], {}, [], 1))
    plans, _ = input_plan(request, DAYS, DAYS, history=0)
    assert plans[0].sessions == 4 and plans[0].missing_dates == [DAYS[2], DAYS[4]]
    assert plans[1].missing_dates == []


def test_cli_mcp_series_preflight_and_partial_report_agree(prices):
    request = query()
    for args, fields in [
        (["--plan"], {"plan": True}),
        (["--report", "factors", "--counts-only"], {"report": "factors", "counts_only": True}),
    ]:
        cli = CliRunner().invoke(app, ["program", "-", *args], input=request.model_dump_json())
        assert cli.exit_code == 0
        reply = server._handle_request({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "kan_program", "arguments": {"program": request.model_dump(mode="json"), **fields}},
        })
        assert reply["result"]["structuredContent"] == json.loads(cli.stdout)
        assert "本地样本第" not in cli.stdout and "available_date" not in cli.stdout


@pytest.mark.parametrize("patch", [
    {"source": " "}, {"unit": ""}, {"source": None}, {"rows": []}, {"field": "volume"},
    {"rows": [point(A, DAYS[0], 2), point(A, DAYS[0], None)]},
    {"rows": [point(A, DAYS[0], 2, DAYS[1])]}, {"rows": [point(A, DAYS[0], True)]},
    {"rows": [point("1", DAYS[1], 2)]}, {"rows": [point(A, DAYS[0], "1.2")]},
    {"rows": [point(A, DAYS[0], np.inf)]}, {"rows": [{"symbol": A, "date": DAYS[0], "value": 1}]},
])
def test_series_rejects_impossible_dates_duplicates_and_invalid_source_or_values(patch):
    with pytest.raises(ValidationError):
        SeriesInput.model_validate({**series([point(A, DAYS[1], 1)]), **patch})
