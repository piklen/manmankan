"""用户先筛再问的命令行与 MCP 路径。仅使用隔离的测试数据。"""

import json

import pandas as pd
import pytest
from typer.testing import CliRunner

from kan.cli import app
from kan.mcp.server import TOOLS
from kan.service import experiments, market_study, trend_search

CODES = ["000001", "300001", "688001", "920001", "000002"]


@pytest.fixture
def local_data(monkeypatch):
    sessions = pd.bdate_range("2026-01-05", periods=5).date.tolist()
    prices = [
        [12, 11, 10, 11, 12],  # 主板，本日连续涨两天
        [8, 9, 10, 11, 12],    # 创业板，至少四天，市值与换手资料不足
        [7, 8, 9, 10, 9],      # 科创板，退出
        [9, 8, 9, 10, 11],     # 北交所，本日连续涨两天
        [12, 11, 10, 11],      # 当日缺行情
    ]
    frames = {
        code: market_study.prepare_history(pd.DataFrame({
            "date": sessions[:len(values)], "open": values, "high": values,
            "low": values, "close": values, "volume": 1000.0,
        }), sessions)
        for code, values in zip(CODES, prices, strict=True)
    }

    def reader(symbols, days, **_kwargs):
        return lambda symbol: frames[symbol].loc[:days[-1]]

    def member_names(universe, codes):
        return [(symbol, "样本" + symbol) for symbol in (codes if universe == "codes" else CODES)]

    def metrics(day, columns, *, sync=False):
        assert not sync
        return pd.DataFrame({
            "symbol": [CODES[0]], "total_mv": [1_500_000.0],
            "turnover_rate": [sessions.index(day) + 1.0],
        })

    monkeypatch.setattr(trend_search, "resolve_market_calendar", lambda day: (sessions, day or sessions[-1]))
    monkeypatch.setattr(trend_search, "resolve_study_members", member_names)
    monkeypatch.setattr(trend_search, "_industries", lambda: {})
    monkeypatch.setattr(trend_search, "cached_history_reader", reader)
    monkeypatch.setattr("kan.data.metrics.exact_market_metrics", metrics)
    return sessions


def run_trend(*args, stdin=None):
    result = CliRunner().invoke(app, ["trend", *args], input=stdin)
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def test_summary_evidence_board_scope_and_mcp(local_data):
    args = [
        "--universe", "all", "--board", "main,chinext", "--board", "star",
        "--up-days", "2", "--compare-to", "previous_session",
        "--show", "market_cap_yi", "--show", "turnover_rate",
        "--show", "turnover_sum_pct:2,turnover_mean_pct:2",
    ]
    summary = run_trend(*args, "--summary")
    assert summary["query"]["boards"] == ["main", "chinext", "star"]
    assert summary["as_of"] == str(local_data[-1])
    assert summary["matched_codes"] == CODES[:2]
    assert summary["coverage"]["total"] == 4 and summary["coverage"]["missing"] == 1
    assert sum(summary["missing_reasons"].values()) == 1
    assert not {"scope_codes", "missing_rows", "industries"} & summary.keys()
    first, second = summary["rows"]
    assert not {"sparkline", "returns", "positions", "gap_dates"} & first.keys()
    assert first["values"] == {
        "up_days": 2, "market_cap_yi": 150, "turnover_rate": 5,
        "turnover_sum_pct.2": 9, "turnover_mean_pct.2": 4.5,
    }
    assert first["current_segment"] == {
        "direction": "up", "bound": "exact", "days": 2, "return_pct": pytest.approx(20),
        "base_date": str(local_data[2]), "start_date": str(local_data[3]),
    }
    assert second["current_segment"]["bound"] == "at_least"
    assert second["lower_bounds"] == ["up_days"]
    assert second["values"]["turnover_rate"] is None
    assert summary["column_missing"]["turnover_rate"] == 1
    comparison = summary["comparison"]
    assert comparison["entered_codes"] == ["000001"]
    assert comparison["continued_codes"] == ["300001"]
    assert comparison["exited_codes"] == ["688001"]
    assert comparison["coverage"]["uncertain"] == 1
    assert summary["warnings"]
    mcp = TOOLS["kan_trend"]
    assert {"columns", "boards", "summary", "sync"} <= mcp.input_schema["properties"].keys()
    assert json.loads(mcp.handler({**summary["query"], "summary": True})["stdout"]) == summary
    full = run_trend(*args, "--format", "json")
    assert [row["symbol"] for row in full["rows"]] == summary["matched_codes"]
    assert full["rows"][1]["values"]["turnover_rate"] is None
    seen = run_trend("--from-result", "-", "--where", "market_cap_yi:gt:100",
                     "--show", "turnover_rate", "--summary", stdin=json.dumps(summary))
    assert seen["matched_codes"] == ["000001"] and seen["coverage"]["missing"] == 1


def test_counts_only_preserves_coverage_without_codes_or_recheck(local_data):
    args = [
        "--codes", ",".join(CODES), "--up-days", "2", "--show", "turnover_rate",
        "--compare-to", "previous_session",
    ]
    summary = run_trend(*args, "--summary")
    expected = {
        key: summary[key] for key in (
            "as_of", "coverage", "common_data_date", "common_data_count",
            "missing_reasons", "column_missing", "warnings",
        )
    }
    expected["comparison"] = {key: summary["comparison"][key] for key in ("as_of", "coverage")}
    assert expected["comparison"]["coverage"]["entered"] > 0
    assert expected["column_missing"]["turnover_rate"] > 0
    assert expected["missing_reasons"]
    tool = TOOLS["kan_trend"]
    assert tool.input_schema["properties"]["counts_only"]["default"] is False
    for include_summary in (False, True):
        extra = ["--summary"] if include_summary else []
        counted = run_trend(*args, "--counts-only", *extra)
        assert counted == expected
        assert all(code not in json.dumps(counted) for code in CODES)
        mcp = tool.handler({**summary["query"], "summary": include_summary, "counts_only": True})
        assert json.loads(mcp["stdout"]) == counted
    rejected = CliRunner().invoke(
        app, ["trend", "--from-result", "-", "--browse", "--counts-only"], input=json.dumps(expected),
    )
    assert rejected.exit_code != 0
    assert "error" in json.loads(rejected.stdout)


@pytest.mark.parametrize("full", [True, False])
def test_recheck_uses_only_matches_and_not_previous_filters_or_date(local_data, tmp_path, full):
    first = run_trend(
        "--universe", "all", "--board", "main,chinext,star", "--up-days", "2",
        "--as-of", str(local_data[-2]), *(["--format", "json"] if full else ["--summary"]),
    )
    raw = json.dumps(first, ensure_ascii=False)
    source = tmp_path / "private-report.json"
    source.write_text(raw, encoding="utf-8-sig")
    output = run_trend(
        "--from-result", str(source) if full else "-", "--show", "up_days",
        "--summary", "--format", "json", stdin=None if full else raw,
    )
    query = output["query"]
    assert query["codes"] == ["300001", "688001"] and query["universe"] == "codes"
    assert query["as_of"] is None and not query["boards"] and not query["conditions"]
    assert output["as_of"] == str(local_data[-1])
    assert output["matched_codes"] == query["codes"]
    assert output["rows"][1]["values"]["up_days"] == 0
    assert source.name not in json.dumps(output)
    duplicate = {**first, "rows": [first["rows"][0], first["rows"][0]]}
    invalid = CliRunner().invoke(app, ["trend", "--from-result", "-", "--show", "up_days", "--summary"],
                                 input=json.dumps(duplicate))
    assert invalid.exit_code == 1 and "不一致" in json.loads(invalid.stdout)["error"]["message"]


def test_literal_comparison_and_empty_recheck(local_data, monkeypatch):
    args = ["--codes", "000001,688001", "--summary"]
    shortcut = run_trend(*args, "--up-days", "2", "--comparison", "lte")
    literal = run_trend(*args, "--where", "up_days:lte:2")
    assert shortcut["matched_codes"] == ["000001"]
    assert literal["matched_codes"] == ["000001", "688001"]
    empty = run_trend(*args, "--up-days", "4")
    monkeypatch.setattr("kan.cli.trend_cmds.search_trends", lambda *_: pytest.fail("unexpected run"))
    mismatch = {**literal, "matched_codes": ["000001"]}
    for result, message in ((empty, "没有命中"), (mismatch, "不一致")):
        rejected = CliRunner().invoke(app, ["trend", "--from-result", "-", "--summary", "--browse"],
                                      input=json.dumps(result))
        assert rejected.exit_code == 1
        assert message in json.loads(rejected.stdout)["error"]["message"]


@pytest.mark.parametrize("args", [
    ["--board", "main", "--show", "turnover_rate"],
    ["--universe", "all", "--board", "main,bad", "--browse"],
    ["--universe", "all", "--show", "turnover_sum_pct"],
    ["--universe", "all", "--show", "turnover_rate:5"],
    ["--from-result", "-", "--codes", "600519", "--browse"],
    ["--from-result", "-", "--universe", "all", "--browse"],
    ["--from-result", "-", "--from-result", "-", "--browse"],
    ["--from-result", "-", "--browse"],
    ["--from-result", "hidden-private-path.json", "--browse"],
])
def test_invalid_inputs_never_fall_back_to_all(args, monkeypatch):
    monkeypatch.setattr("kan.cli.trend_cmds.search_trends", lambda *_: pytest.fail("unexpected run"))
    result = CliRunner().invoke(app, ["trend", *args, "--summary"], input='{"secret":"private-data"}')
    assert result.exit_code == 1
    assert json.loads(result.stdout)["error"]["message"]
    assert "private-data" not in result.stdout and "hidden-private-path" not in result.stdout


def test_mcp_experiment_sync_is_explicit_and_not_part_of_result(monkeypatch, local_data):
    calls = []
    monkeypatch.setattr(experiments, "sync_experiment_history", calls.append)
    tool = TOOLS["kan_experiment"]
    request = {"universe": "codes", "codes": ["000001"], "variants": [
        {"name": "近期变化", "conditions": [{"field": "up_days", "operator": "gt", "value": 0}]},
    ]}
    full = json.loads(tool.handler(request)["stdout"])
    assert not calls and "sync" not in full["query"]
    short = json.loads(tool.handler({**request, "sync": True, "summary": True})["stdout"])
    assert short["variants"][0]["matched_codes"] == ["000001"]
    assert [query.model_dump(mode="json") for query in calls] == [full["query"]]


def test_mcp_codes_alone_are_an_explicit_scope_and_empty_never_expands(local_data):
    tool = TOOLS["kan_trend"]
    payload = {"codes": ["000001"], "columns": [{"field": "turnover_rate"}], "summary": True}
    result = json.loads(tool.handler(payload)["stdout"])
    assert result["query"]["universe"] == "codes"
    assert result["matched_codes"] == ["000001"]
    with pytest.raises(ValueError, match="至少填写一个股票代码"):
        tool.handler({**payload, "codes": []})
    with pytest.raises(ValueError, match="from_result"):
        tool.handler({**payload, "from_result": "prior.json"})


def test_show_only_terminal_and_help(local_data):
    runner = CliRunner()
    env = {"COLUMNS": "180", "TERM": "dumb", "NO_COLOR": "1"}
    text = runner.invoke(app, ["trend", "--codes", "000001", "--show", "turnover_sum_pct:2"], env=env)
    assert text.exit_code == 0
    assert "2日区间换手率合计=9%" in text.stdout and "上涨 2 天" in text.stdout
    help_text = runner.invoke(app, ["trend", "--help"], env=env)
    assert "up_days:lte:2" in help_text.stdout and "包含 0 天" in help_text.stdout
    assert "连续上涨 1–2 天" in help_text.stdout
