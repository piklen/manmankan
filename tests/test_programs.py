"""研究程序的端到端契约、取样与显式补数。使用合成行情和隔离范围。"""

import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from kan.api import ResearchProgram, program_examples, run_program
from kan.cli import app
from kan.service import market_study, trend_search
from kan.web.app import create_app

PRICES = {
    "000001": [100, 100, 100, 100, 100, 100, 110, 120, 130, 140],
    "000002": [110, 100, 100, 100, 100, 100, 110, 110, 100, 105],
    "000003": [102, 104],
}
DAYS = pd.bdate_range("2026-01-05", periods=10).date.tolist()


@pytest.fixture
def data(monkeypatch):
    def read(symbols, days, **kwargs):
        def frame(code):
            values = PRICES[code]
            source = pd.DataFrame({
                "date": DAYS[-len(values):], "open": values, "high": values, "low": values,
                "close": values, "volume": 10.0, "amount": 100.0,
            })
            return market_study.prepare_history(source, days, through_cutoff=True)
        return frame

    def scope(universe, codes):
        return [(code, "样本" + code) for code in (codes or list(PRICES)[:2])]

    def dates(day, **kwargs):
        return DAYS, day or DAYS[-1]

    monkeypatch.setattr(market_study, "resolve_market_calendar", dates)
    monkeypatch.setattr(market_study, "cached_history_reader", read)
    monkeypatch.setattr(trend_search, "resolve_market_calendar", dates)
    monkeypatch.setattr(trend_search, "resolve_study_members", scope)
    monkeypatch.setattr(trend_search, "cached_history_reader", read)
    monkeypatch.setattr(trend_search, "_industries", lambda: dict.fromkeys(PRICES, "样本行业"))
    monkeypatch.setattr(market_study, "refresh_market_directory", lambda: None)
    fetched = []
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda days, **kw: fetched.append(days))
    return fetched


def cli(*args, stdin="", exit_code=0):
    result = CliRunner().invoke(app, list(args), input=stdin)
    assert result.exit_code == exit_code, (result.output, result.exception)
    return json.loads(result.stdout)


def test_web_cli_and_python_share_one_program_and_scope(data, tmp_path):
    request = {"rules": {"涨幅": "close / lag(close,1) - 1"}, "event": "涨幅 > 0",
               "lookback_days": 4, "paths": {"windows": [1, 3]}, "detail_limit": 1}
    client = TestClient(create_app(session_required=False, recover_jobs=False),
                        base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"})
    endpoint = "/api/v1/programs"
    examples = client.get(endpoint + "/examples").json()
    assert [e["id"] for e in examples] == [e["id"] for e in cli("program", "--examples")]
    for example in examples:
        template = cli("program", "--example", example["id"])
        assert template["event"] == ""
        assert not cli("program", "-", "--check", stdin=json.dumps(template), exit_code=2)["ok"]
        filled = cli("program", "--example", example["id"], "--event", "close > open")
        checked = cli("program", "-", "--check", stdin=json.dumps(filled))
        assert checked["program"] == {**example["program"], "event": "close > open"}
    fixed = client.post(endpoint + "/freeze", json=request).json()
    assert fixed["as_of"] and fixed["frozen_scope"]["members"] and not data
    assert client.post(endpoint + "/validate", json=fixed).json() == fixed
    assert client.post(endpoint + "/freeze", json=fixed).status_code == 400
    verified = client.post(endpoint + "/validate", json=request).json()
    web = client.post(endpoint + "/run", json={"program": verified}).json()
    assert web == run_program(ResearchProgram.model_validate(request)).model_dump(mode="json")
    args = json.dumps(request)
    full = cli("program", "-", stdin=args)
    assert full.pop("matched_codes") == ["000001", "000002"]
    assert web == full and not data
    assert web["truncated"] and len(web["events"]) == 1
    assert web["coverage"]["events"] == 3
    assert web["summaries"][1]["complete"] == 2
    assert web["events"][0]["paths"][0]["status"] == "pending"
    summary = cli("program", "-", "--summary", stdin=args)
    assert "events" not in summary and summary["matched_codes"] == ["000001", "000002"]
    for source in [web, summary]:
        second = cli("trend", "--from-result", "-", "--show", "amount_yi", "--summary", stdin=json.dumps(source))
        assert second["matched_codes"] == summary["matched_codes"]
    path = tmp_path / "first.json"
    path.write_text(args)
    again = cli("program", str(path), "--from-result", "-", "--summary", stdin=json.dumps(second))
    assert again == summary
    bad = cli("program", str(path), "--from-result", "-", stdin=json.dumps({**summary, "matched_codes": []}), exit_code=2)
    assert not bad["ok"]
    failure = client.post(endpoint + "/validate", json={"event": "lag(close,-1)>0", "title": "private-data"})
    assert failure.status_code == 422 and "private-data" not in failure.text and "lag" in failure.text


@pytest.mark.parametrize(("policy", "expected"), [("first", 1), ("every", 4), ("non_overlapping", 2)])
def test_warmup_and_cutoff_cannot_see_future_prices(data, policy, expected):
    request = ResearchProgram(
        universe="codes", codes=["000001"], lookback_days=4, sample_policy=policy,
        event="close > lag(close, 1)", paths={"windows": [2]},
    )
    result = run_program(request)
    assert result.coverage.events == expected
    assert result.coverage.matched == 1
    assert result.events[-1].date == DAYS[6]
    early = run_program(request.model_copy(update={"as_of": DAYS[7]}))
    assert early.as_of == DAYS[7] and early.events[-1].paths[0].status == "pending"
    assert early.events[-1].paths[0].observed_days == 1
    assert early.summaries[0].complete == 0


def test_missing_official_name_and_short_history(data):
    request = ResearchProgram.model_validate({
        "universe": "codes", "codes": list(PRICES), "exclude_st": True, "lookback_days": 5,
        "metrics": {"wave": {"field": "swing_count", "window": 4}},
        "rules": {"rank": "industry_percentile(close)"}, "event": "close > 0",
    })
    result = run_program(request)
    assert result.coverage.missing == 1 and result.coverage.matched == 2
    assert result.current[0].peer_counts == {"industry_percentile(close)": 2}
    assert any("简称" in message for message in result.warnings)
    result = run_program(request.model_copy(update={"exclude_st": False}))
    assert result.coverage.matched == 3 and result.current[-1].values["wave"] is None
    assert result.current[0].peer_counts == {"industry_percentile(close)": 3}


def test_index_return_uses_identical_stock_math(data, monkeypatch):
    def benchmark(name, sessions, **kwargs):
        return np.array([PRICES["000001"][DAYS.index(d)] for d in sessions], dtype=float)

    monkeypatch.setattr("kan.data.index_history.index_closes", benchmark)
    template = next(e.program for e in program_examples() if e.id == "index")
    request = ResearchProgram.model_validate({**template.model_dump(), "event": "cross_above(spread, 0)"})
    result = run_program(request.model_copy(update={"universe": "codes", "codes": ["000001"]}))
    assert result.coverage.historical_evaluated == 4
    assert result.coverage.historical_matched == 0


def test_sync_accounts_for_formula_and_column_windows(data):
    request = ResearchProgram.model_validate({
        "metrics": {"p": {"field": "position", "window": 3}}, "event": "lag(p, 2) >= 0",
        "lookback_days": 1, "sample_policy": "every",
    })
    run_program(request, sync=True)
    assert data == [DAYS[-5:]]


def test_large_number_of_cross_sections_fails_at_validation():
    with pytest.raises(ValueError, match="横截面"):
        ResearchProgram(event="close > 1", rules={f"x{i}": f"scope_excess(close + {i})" for i in range(17)})
