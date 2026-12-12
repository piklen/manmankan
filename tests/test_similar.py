"""设计已知距离的案例，检查时间隔离、后续路径与输出投影。"""
import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from typer.testing import CliRunner

from kan.api import ResearchProgram, program_output, run_program
from kan.cli import app
from kan.core.event_paths import event_path
from kan.mcp import server
from kan.service import market_study as study
from kan.service import programs
from kan.service.program_report import ProgramPanel
from kan.web.app import create_app

DAYS = [date(2026, 5, 1) + timedelta(days=i) for i in range(10)]
CODES = ["000001", "000002", "000003", "000004"]
BASE = {
    "title": "案例核查", "lookback_days": 8, "sample_policy": "every",
    "event": "close > 0", "rules": {"有量": "volume > 0", "数值": "close / 2"},
    "paths": {"windows": [1, 2]},
}
REFERENCE = {"reference": CODES[0], "window": 2}


@pytest.fixture
def market(monkeypatch):
    frames = {}
    for i, code in enumerate(CODES):
        prices = np.full(10, 10.0 * (i + 1))
        if i == 1:
            prices[5] = np.nan
        if i == 2:
            prices[3:] *= 1.1
        frames[code] = pd.DataFrame({
            "date": DAYS, "open": prices, "high": prices, "low": prices,
            "close": prices, "volume": np.full(10, 0. if i == 2 else 50.),
        })

    def read(codes, days):
        return lambda symbol: study.prepare_history(frames[symbol], days)

    monkeypatch.setattr(study, "resolve_market_calendar", lambda day, **_: (DAYS, day or DAYS[-1]))
    monkeypatch.setattr(study, "cached_history_reader", read)
    class Daily:
        def get(self, code):
            return frames[code].assign(adj_factor=1.)

    monkeypatch.setattr("kan.data.ohlc_history.CachedDailyHistory", lambda *a, **kw: Daily())
    monkeypatch.setattr(programs, "_trend_scope", lambda q: (
        [(c, c) for c in CODES], dict(zip(CODES, ["甲", "甲", "乙", None], strict=True)), [], 0,
    ))
    return frames


def case(**options):
    return run_program(ResearchProgram.model_validate({
        **BASE, "analysis": {"only": True, "similar": {**REFERENCE, **options}},
    }))


def test_history_excludes_shared_days_and_selects_before_outcomes(market):
    report = case(same_industry=True, one_per_symbol=True).analysis.similar
    assert report.candidates == 31 and report.excluded_time == 19
    assert report.excluded_industry == report.missing_industry == 3
    assert report.comparable == 6 and report.returned == 2 and report.distinct_symbols == 2
    assert all(c.date == DAYS[4] and c.distance == 0 for c in report.cases)
    assert [c.symbol for c in report.cases] == CODES[:2]
    assert report.cases[1].outcomes[0].status == "missing"
    assert report.windows[0].complete == report.windows[0].missing == report.windows[0].flat == 1
    market[CODES[1]].loc[5, ["close", "open", "high", "low"]] = 30.
    updated = case(same_industry=True, one_per_symbol=True).analysis.similar
    assert [(c.symbol, c.date, c.distance) for c in updated.cases] == [(c.symbol, c.date, c.distance) for c in report.cases]
    assert updated.windows[0].median_return_pct == pytest.approx(25)
    assert updated.windows[0].positive == 1


def test_current_scaled_fields_volume_missing_and_threshold(market):
    opts = {"mode": "current", "fields": {"数值": 5}, "volume_scale": 10}
    report = case(**opts, limit=1).analysis.similar
    assert not report.windows and report.truncated
    assert report.candidates == 3 and report.missing_values == 1 and report.comparable == 2
    first = report.cases[0]
    assert first.symbol == CODES[1] and first.field_deltas == {"数值": 5}
    assert first.distance == pytest.approx(np.sqrt(1 / 3))
    assert first.volume_rmse_pp == 0 and first.price_rmse_pp == 0
    assert case(**opts, max_distance=0.5).analysis.similar.within_distance == 0
    with pytest.raises(ValueError, match="缺少完整"):
        case(**{**opts, "reference": CODES[2]})
    with pytest.raises(ValueError, match="行业未知"):
        case(reference=CODES[-1], same_industry=True)
    with pytest.raises(ValueError, match="不在截止日"):
        case(reference="999999")


@pytest.mark.parametrize("invalid", [
    {"fields": {"有量": 1}}, {"fields": {"未定义": 1}}, {"window": 1}, {"window": True},
    {"price_scale": 0}, {"volume_scale": -1}, {"mode": "current", "one_per_symbol": True},
])
def test_reject_invalid_settings_before_io(invalid):
    with pytest.raises(ValidationError):
        case(**invalid)


def test_forward_panel_matches_event_paths_including_gaps(market):
    p = ResearchProgram.model_validate(BASE)
    raw = {key: np.array([f[key].tolist() for f in market.values()]) for key in ("open", "high", "low", "close")}
    prices = {k: v * np.arange(1, 11) for k, v in raw.items()}
    prices["high"][0, 4] = 1
    prices["low"][-1, 9] = 0
    panel = ProgramPanel(
        p, [(c, c) for c in CODES], [None] * len(CODES), 0, DAYS, np.ones(10, bool), raw, set(), {}, None,
        path_prices=prices,
    )
    for i in range(len(CODES)):
        frame = pd.DataFrame({k: v[i] for k, v in prices.items()}, index=DAYS)
        frame["valid"] = np.isfinite(raw["close"][i])
        for j in np.flatnonzero(frame["valid"]):
            if j < len(DAYS) - p.lookback_days:
                continue
            for path in event_path(frame, j, p.paths, [True] * 10):
                aligned = panel.forward(path.window)
                assert aligned is panel.forward(path.window)
                assert aligned.returns.shape == (len(CODES), p.lookback_days)
                col = j - aligned.start
                assert getattr(aligned, path.status)[i, col]
                if path.status == "complete":
                    assert aligned.returns[i, col] == pytest.approx(path.return_pct)
                else:
                    assert np.isnan(aligned.returns[i, col])


def mcp(name, **options):
    return server._handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": options},
    })


def test_mixed_analysis_and_token_limited_views(market):
    opts = {
        "timeline": True, "audit": {"rules": ["有量"], "trace": {"status": "removed"}},
        "similar": REFERENCE, "profiles": {"windows": [2], "reference": CODES[1]},
        "factors": {"fields": ["数值"], "daily": True},
    }
    program = {**BASE, "analysis": {**opts, "only": True}}
    result = run_program(ResearchProgram.model_validate(program))
    normal = run_program(ResearchProgram.model_validate({**BASE, "analysis": opts}))
    assert result.analysis == normal.analysis and result.coverage == normal.coverage
    assert not result.events and not result.summaries and normal.events and normal.summaries
    assert result.current == normal.current
    counts = program_output(result, counts_only=True)
    assert all(code not in json.dumps(counts) for code in CODES)
    assert "daily" not in counts["analysis"]["factors"]
    assert "trace" not in program_output(result, report="audit")["analysis"]["audit"]
    assert "rows" in program_output(result, report="trace")["analysis"]["audit"]["trace"]
    assert program_output(result, report="factors")["analysis"]["factors"]["daily"]
    assert "codes" not in program_output(result, report="timeline")["analysis"]["timeline"][0]
    partial = program_output(result, report="similar")
    assert "matched_codes" not in partial and list(partial["analysis"]) == ["similar"]
    assert mcp("kan_program", program=program, report="similar")["result"]["structuredContent"] == partial
    assert mcp("kan_program", program=program, report="trace", counts_only=True)["error"]
    assert mcp("kan_program", program=BASE, report="audit")["error"]
    response = CliRunner().invoke(app, ["program", "-", "--report", "similar"], input=json.dumps(program))
    assert response.exit_code == 0, response.output
    assert json.loads(response.stdout) == partial


def test_trend_conversion_without_reading_data():
    source = {"conditions": [{"field": "return_pct", "window": 2, "operator": "gt", "value": 0}]}
    args = {"mode": "audit", "source": source, "lookback_days": 10, "windows": [1, 3]}
    converted = mcp("kan_trend_program", **args)["result"]["structuredContent"]
    result = CliRunner().invoke(app, ["program", "-", "--from-trend", "audit", "--lookback", "10",
                                      "--windows", "1,3"], input=json.dumps(source))
    assert result.exit_code == 0 and json.loads(result.stdout) == converted
    program = ResearchProgram.model_validate(converted)
    assert program.analysis.only and program.analysis.audit.rules == list(program.rules)
    assert program.lookback_days == 10 and program.paths.windows == [1, 3]
    with TestClient(create_app(session_required=False, recover_jobs=False),
                    base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"}) as client:
        response = client.post("/api/v1/programs/from-trend", json=args)
        assert response.status_code == 200, response.text
        assert ResearchProgram.model_validate(response.json()) == program
