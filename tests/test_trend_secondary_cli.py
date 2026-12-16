"""CLI 的无窗口、单窗口和双参数指标共用一次真实筛选计算。"""

import json

import pandas as pd
import pytest
from typer.testing import CliRunner

from kan.cli import app
from kan.service import market_study, trend_search


@pytest.fixture
def history(monkeypatch):
    sessions = pd.bdate_range("2026-01-05", periods=70).date.tolist()
    close = range(11, 81)
    frame = market_study.prepare_history(pd.DataFrame({
        "date": sessions, "open": close, "high": close, "low": close,
        "close": close, "volume": 1000.0,
    }), sessions)

    def reader(symbols, days, **kwargs):
        return lambda symbol: frame.loc[:days[-1]]

    monkeypatch.setattr(trend_search, "resolve_market_calendar", lambda day, **kwargs: (sessions, sessions[-1]))
    monkeypatch.setattr(trend_search, "resolve_study_members", lambda *_: [("000001", "样本")])
    monkeypatch.setattr(trend_search, "_industries", lambda: {})
    monkeypatch.setattr(trend_search, "cached_history_reader", reader)
    monkeypatch.setattr("kan.data.metrics.exact_market_metrics", lambda *_args, **_kwargs: pd.DataFrame({
        "symbol": ["000001"], "turnover_rate": [1.0], "turnover_rate_f": [2.5],
    }))


def _run(*args):
    return CliRunner().invoke(app, ["trend", "--codes", "000001", *args],
                              env={"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "260"})


def test_conditions_and_columns_keep_secondary_in_keys_and_values(history):
    result = _run(
        "--where", "up_days:gte:2", "--where", "return_pct:20:gt:0",
        "--where", "ma_spread_pct:5:10:gt:0", "--where", "positive_segments:5:4:eq:4",
        "--show", "ma_spread_pct:5:20,ma_change_pct:20:5,past_return_pct:20:40",
        "--show", "return_ex_top_pct:20:1", "--show", "turnover_rate,free_turnover_rate",
        "--summary",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["matched_codes"] == ["000001"]
    assert [item["secondary"] for item in payload["query"]["conditions"]] == [None, None, 10, 4]
    assert payload["rows"][0]["values"] == pytest.approx({
        "up_days": 69, "return_pct.20": 100 / 3,
        "ma_spread_pct.5.10": 250 / 75.5, "ma_spread_pct.5.20": 750 / 70.5,
        "positive_segments.5.4": 4, "past_return_pct.20.40": 100,
        "return_ex_top_pct.20.1": 1900 / 61, "ma_change_pct.20.5": 500 / 65.5,
        "turnover_rate": 1, "free_turnover_rate": 2.5,
    })


def test_terminal_distinguishes_parameters_in_threshold_actual_and_comparison(history):
    result = _run("--where", "ma_spread_pct:5:10:lt:3.33", "--compare-to", "previous_session",
                  "--show", "ma_spread_pct:5:20,positive_segments:5:4")
    assert result.exit_code == 0, result.output
    assert "5日/10日均线差 lt 3.33%" in result.stdout
    assert result.stdout.count("5日/10日均线差=") == 2
    assert "5日/20日均线差=" in result.stdout
    assert "5日×4段上涨区间数=4段" in result.stdout


@pytest.mark.parametrize(("option", "text", "message"), [
    ("--show", "ma_spread_pct:5", "第二参数"),
    ("--where", "ma_spread_pct:5:5:gt:0", "与第一窗口不同"),
    ("--show", "ma_change_pct:5:1:10", "--show 格式"),
    ("--where", "positive_segments:5:2:4:gt:0", "--where 格式"),
    ("--show", "positive_segments:5:abc", "第二参数必须是整数"),
    ("--where", "past_return_pct:5:361:gt:0", "1–360"),
    ("--show", "ma_change_pct:5:0", "1–360"),
    ("--where", "return_ex_top_pct:5:5:gt:1", "小于窗口"),
    ("--show", "return_pct:5:10", "不需要第二参数"),
])
def test_bad_secondary_reports_actionable_json_error(option, text, message):
    result = _run(option, text, "--summary")
    assert result.exit_code == 1
    error = json.loads(result.stdout)["error"]["message"]
    assert option in error and message in error
