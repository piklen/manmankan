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

    monkeypatch.setattr(trend_search, "resolve_market_calendar", lambda day, **kwargs: (sessions, day or sessions[-1]))
    monkeypatch.setattr(trend_search, "resolve_study_members", member_names)
    monkeypatch.setattr(trend_search, "_industries", lambda: {})
    monkeypatch.setattr(trend_search, "cached_history_reader", reader)
    monkeypatch.setattr("kan.data.metrics.exact_market_metrics", metrics)
    return sessions


def run_trend(*args, stdin=None):
    result = CliRunner().invoke(app, ["trend", *args], input=stdin)
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


@pytest.fixture
def trend_snapshot(monkeypatch):
    days = pd.bdate_range(end="2026-12-16", periods=20).date.tolist()
    industries = {
        "000001": "电子", "000002": "通信", "000003": "计算机", "000004": "电子",
        "000005": "银行", "300001": "通信", "000006": "计算机", "000007": "甲,乙",
    }
    members = [(code, "ST样本" if code == "000006" else "样本") for code in industries]

    def read(code):
        prices = list(range(10, 30))
        if code == "000002":
            prices.reverse()
        if code == "000004":
            prices.pop()
        return market_study.prepare_history(pd.DataFrame({
            "date": days[:len(prices)], "open": prices, "high": prices,
            "low": prices, "close": prices, "volume": 1000.0,
        }), days)

    monkeypatch.setattr(trend_search, "resolve_market_calendar", lambda day, **kwargs: (days, day or days[-1]))
    monkeypatch.setattr(trend_search, "resolve_study_members", lambda universe, codes: [
        pair for pair in members if universe == "all" or pair[0] in codes
    ])
    monkeypatch.setattr(trend_search, "_industries", lambda: industries)
    monkeypatch.setattr(trend_search, "cached_history_reader", lambda *args, **kwargs: read)
    return days


def test_industry_lists_preserve_scope_and_reject_invalid_input(trend_snapshot):
    args = [
        "--universe", "all", "--as-of", "2026-12-16", "--board", "main", "--exclude-st",
        "--where", "ma_bias_pct:20:gt:0", "--where", "return_pct:5:gt:0", "--summary",
    ]
    separate = run_trend(*args, "--industry", "电子", "--industry", "通信", "--industry", "计算机")
    assert separate["coverage"] == {
        "total": 4, "evaluated": 3, "matched": 2, "missing": 1, "excluded_st": 1, "self_matches_excluded": 0,
    }
    assert separate["matched_codes"] == ["000001", "000003"]
    assert run_trend(*args, "--industry", "电子,通信,计算机") == separate
    assert run_trend(*args, "--industry", "电子， 通信", "--industry", "计算机,电子") == separate
    assert run_trend(*args, "--industry", "甲,乙")["matched_codes"] == ["000007"]
    outside = run_trend("--codes", "000001", "--industry", "通信", "--up-days", "1", "--summary")
    assert outside["coverage"]["total"] == 0
    assert outside["condition_coverage"]["up_days"]["status"] == "empty_scope"
    assert not any("--sync" in warning for warning in outside["warnings"])
    for bad in ("", " ", ",", "电子,,通信", "电子、通信", "电子,不存在"):
        result = CliRunner().invoke(app, ["trend", *args, "--industry", bad])
        assert result.exit_code == 1
        assert "--industry" in json.loads(result.stdout)["error"]["message"]


def test_industry_requires_a_directory_even_for_unclassified(local_data, monkeypatch):
    args = ["--universe", "all", "--industry", "未分类", "--browse", "--summary"]
    result = CliRunner().invoke(app, ["trend", *args])
    assert result.exit_code == 1 and "--industry" in json.loads(result.stdout)["error"]["message"]

    def refresh():
        monkeypatch.setattr(trend_search, "_industries", lambda: {CODES[0]: "甲,乙"})

    monkeypatch.setattr(market_study, "refresh_market_directory", refresh)
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda days: {})
    assert run_trend("--universe", "all", "--industry", "甲,乙", "--browse", "--sync", "--summary")["matched_codes"] == [CODES[0]]
    assert run_trend(*args)["coverage"]["total"] == len(CODES) - 1


def test_invalid_industry_stops_before_sync_and_never_expands_in_json(trend_snapshot, monkeypatch):
    from fastapi.testclient import TestClient

    from kan.web.app import create_app

    monkeypatch.setattr(market_study, "refresh_market_directory", lambda: None)
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda days: pytest.fail("行业无效时不应补行情"))
    result = CliRunner().invoke(app, [
        "trend", "--universe", "all", "--industry", "电子,不存在", "--browse", "--summary", "--sync",
    ])
    assert result.exit_code == 1 and "不存在" in json.loads(result.stdout)["error"]["message"]
    client = TestClient(create_app(session_required=False, recover_jobs=False),
                        base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"})
    tool = TOOLS["kan_trend"]
    assert json.loads(tool.handler({"industries": ["甲,乙"], "summary": True})["stdout"])["matched_codes"] == ["000007"]
    for names in ([" "], ["电子", ""], ["电子,通信"], ["电子", "不存在"], ["未分类"]):
        if names == ["未分类"]:
            monkeypatch.setattr(trend_search, "_industries", lambda: {})
        query = {"universe": "all", "industries": names}
        with pytest.raises(ValueError, match="行业"):
            tool.handler({**query, "sync": True})
        assert client.post("/api/v1/trends/search", json=query).status_code == 422


def test_trend_without_local_calendar_requires_explicit_sync(monkeypatch):
    from kan.core import trading_calendar

    monkeypatch.setattr(trading_calendar, "_trade_dates_memo", None)
    monkeypatch.setattr(trading_calendar, "_read_cache", lambda: None)
    monkeypatch.setattr(trading_calendar, "_fetch_from_akshare", lambda: pytest.fail("未指定同步时不应联网拉日历"))
    result = CliRunner().invoke(app, ["trend", "--codes", "000001", "--browse", "--summary"])
    assert result.exit_code == 1
    message = json.loads(result.stdout)["error"]["message"]
    assert "交易日历" in message and "--sync" in message


def test_summary_distinguishes_missing_zero_and_no_matches(trend_snapshot, monkeypatch):
    days = trend_snapshot
    codes = ["000001", "000002", "000003"]
    keys = ["top_list_days.20", "hm_detail_days.20", "free_turnover_mean_pct.5", "limit_up_touch_days.5"]
    args = ["--codes", ",".join(codes), "--show", ",".join(key.replace(".", ":") for key in keys), "--summary"]
    synced = set()

    def daily(day, columns, *, sync):
        if sync:
            synced.add((day, frozenset(columns)))
        if (day, frozenset(columns)) not in synced:
            return None
        return pd.DataFrame({"symbol": codes, **{
            field: [0, int(day == days[-1]), None if field == "turnover_rate_f" else 0]
            for field in columns
        }})

    monkeypatch.setattr("kan.data.market_events.exact_market_events", daily)
    monkeypatch.setattr("kan.data.metrics.exact_market_metrics", daily)
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda days: {})
    empty = run_trend(*args)
    assert not synced
    assert empty["coverage"]["matched"] == empty["coverage"]["evaluated"] == 3
    assert empty["coverage"]["missing"] == 0
    assert empty["column_missing"] == dict.fromkeys(keys, 3)
    assert all(row["values"] == dict.fromkeys(keys) for row in empty["rows"])
    assert empty["column_coverage"] == {
        key: {"status": "all_missing", "available": 0, "missing": 3, "zero": 0} for key in keys
    }
    for key in keys:
        assert any(key in warning and "--sync" in warning for warning in empty["warnings"])

    no_hits = run_trend(*args, "--where", "return_pct:5:gt:100")
    assert no_hits["coverage"]["matched"] == 0 and no_hits["coverage"]["evaluated"] == 3
    assert no_hits["condition_coverage"]["return_pct.5"]["status"] == "complete"
    assert no_hits["column_coverage"] == {
        key: {"status": "no_matches", "available": 0, "missing": 0, "zero": 0} for key in keys
    }
    assert not any("--sync" in warning for warning in no_hits["warnings"])

    filtered = [*args, "--where", "top_list_days:20:eq:0", "--where", "top_list_days:20:lte:2",
                "--where", "free_turnover_mean_pct:5:eq:0"]
    unknown = run_trend(*filtered)
    assert unknown["coverage"]["evaluated"] == 0 and unknown["coverage"]["missing"] == 3
    assert unknown["column_coverage"]["top_list_days.20"]["status"] == "no_matches"
    assert unknown["condition_coverage"] == {
        key: {"status": "all_missing", "available": 0, "missing": 3, "zero": 0} for key in (keys[0], keys[2])
    }
    assert any("--sync" in warning and keys[0] in warning and keys[2] in warning for warning in unknown["warnings"])
    assert not synced

    restored = run_trend(*args, "--sync")
    assert restored["coverage"] == empty["coverage"]
    assert restored["rows"][0]["values"] == dict.fromkeys(keys, 0)
    assert restored["rows"][1]["values"]["top_list_days.20"] == 1
    assert restored["rows"][2]["values"]["free_turnover_mean_pct.5"] is None
    assert restored["column_coverage"]["free_turnover_mean_pct.5"] == {
        "status": "partial", "available": 2, "missing": 1, "zero": 1,
    }
    assert restored["column_coverage"]["top_list_days.20"] == {
        "status": "complete", "available": 3, "missing": 0, "zero": 2,
    }
    assert not any("--sync" in warning for warning in restored["warnings"])
    checked = run_trend(*filtered)
    assert checked["matched_codes"] == ["000001"]
    assert checked["coverage"]["evaluated"] == 2 and checked["coverage"]["missing"] == 1
    assert checked["condition_coverage"] == {key: restored["column_coverage"][key] for key in (keys[0], keys[2])}
    assert checked["column_coverage"][keys[2]] == {"status": "complete", "available": 1, "missing": 0, "zero": 1}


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
    assert summary["column_coverage"]["turnover_rate"] == {
        "status": "partial", "available": 1, "missing": 1, "zero": 0,
    }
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
            "missing_reasons", "column_missing", "column_coverage", "condition_coverage", "warnings",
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
