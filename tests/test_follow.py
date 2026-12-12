"""已保存的命中名单和日期固定，追踪只读本地行情，按市场交易日核对。"""

import json
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from kan.cli import app
from kan.mcp import server
from kan.service import market_study, programs, trend_search
from kan.service.follow import FollowRequest, follow_output, run_follow, source_matches

DAYS = pd.bdate_range("2026-01-05", periods=6).date.tolist()
EVENT = DAYS[2]
CODES = ["000003", "000001", "000002"]


def _saved():
    return {
        "as_of": str(EVENT), "first_date": str(DAYS[0]), "matched_codes": CODES,
        "coverage": {
            "total": 5, "evaluated": 4, "matched": 3, "missing": 1, "excluded_st": 0,
            "historical_total": 15, "historical_evaluated": 12, "historical_matched": 7, "events": 3,
        },
        "summaries": [], "warnings": [],
    }


@pytest.fixture
def data(monkeypatch, tmp_path):
    prices = {
        "000001": [100, 99, 100, 108, 105, 110],
        "000002": [100, 98, 100, 98, np.nan, 100],
        "000003": [100, 105, np.nan, 100, 101, 120],
    }
    calls = {"sync": [], "index": [], "calendar": []}

    def calendar(day, *, cache_only=True):
        calls["calendar"].append(cache_only)
        return DAYS, day or DAYS[-1]

    def members(universe, codes):
        assert universe == "codes" and codes
        return [(code, "样本") for code in codes]

    def reader(symbols, days, **kwargs):
        def read(code):
            close = prices.get(code, prices["000001"])
            opening = [100, 100, 90, 102, 110, 125]
            return market_study.prepare_history(pd.DataFrame({
                "date": DAYS, "open": opening, "high": np.maximum(close, opening),
                "low": np.minimum(close, opening), "close": close, "volume": 10,
            }), days)
        return read

    def index(code, days, *, sync):
        calls["index"].append((code, days, sync))
        return np.array([200., 202., 206., 210.])[:len(days)]

    monkeypatch.setattr(market_study, "resolve_market_calendar", calendar)
    monkeypatch.setattr(market_study, "cached_history_reader", reader)
    monkeypatch.setattr(trend_search, "resolve_market_calendar", calendar)
    monkeypatch.setattr(trend_search, "resolve_study_members", members)
    monkeypatch.setattr(trend_search, "cached_history_reader", reader)
    monkeypatch.setattr(trend_search, "_industries", lambda: {})
    monkeypatch.setattr("kan.data.ohlc_history.DATA_DIR", tmp_path)
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", calls["sync"].append)
    monkeypatch.setattr("kan.data.index_history.benchmark_closes", index)
    return calls


def _cli(*args, stdin=""):
    result = CliRunner().invoke(app, list(args), input=stdin)
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def _mcp(name, args):
    return server._handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": args},
    })


def test_cli_mcp_and_python_share_the_original_day_and_all_members(data, tmp_path):
    raw = json.dumps(_saved())
    path = tmp_path / "private-original.json"
    path.write_text(raw, encoding="utf-8-sig")
    opts = [
        "--windows", "1,3", "--windows", "5", "--benchmark", "000300.SH",
        "--rise-pct", "7", "--fall-pct", "2", "--drawdown-pct", "2", "--format", "json",
    ]
    payload = {
        "codes": CODES, "event_date": str(EVENT), "windows": [1, 3, 5],
        "benchmark": "000300.SH", "rise_pct": 7, "fall_pct": 2, "drawdown_pct": 2,
    }
    report = run_follow(FollowRequest.model_validate(payload))
    assert not hasattr(report.summaries[0], "repeat")
    assert not hasattr(report.rows[1].paths[0], "repeat_known")
    full = _cli("follow", str(path), *opts)
    assert full == follow_output(report)
    assert full["event_date"] == str(EVENT) and full["as_of"] == str(DAYS[-1])
    assert "current" not in full and "repeat" not in str(full) and path.name not in str(full)
    assert full["coverage"] == {"total": 3, "evaluated": 2, "missing": 1}
    assert full["codes"] == [row["symbol"] for row in full["rows"]] == CODES
    missing, first, second = full["rows"]
    assert missing["reason"] and missing["close"] is None and not missing["paths"]
    assert first["close"] == 100 and first["paths"][1]["return_pct"] == 10
    assert first["paths"][1]["excess_pct"] == 5 and first["paths"][1]["gap_pct"] == 2
    assert first["paths"][0]["rise"]["day"] == second["paths"][0]["fall"]["day"] == 1
    assert first["paths"][1]["drawdown"]["day"] == 2
    short, medium, long = full["summaries"]
    assert short["complete"] == 2 and medium["complete"] == medium["missing"] == 1
    assert long["pending"] == long["missing"] == 1

    for flags, modes in [
        ([], {}), (["--summary"], {"summary": True}),
        (["--counts-only"], {"counts_only": True}),
        (["--summary", "--counts-only"], {"summary": True, "counts_only": True}),
    ]:
        expected = follow_output(report, **modes)
        assert _cli("follow", "-", *opts, *flags, stdin=raw) == expected
        assert _mcp("kan_follow", {**payload, **modes})["result"]["structuredContent"] == expected
        if modes.get("counts_only"):
            assert "codes" not in expected and "rows" not in expected
            assert all(code not in str(expected) for code in CODES)
        elif modes.get("summary"):
            assert "rows" not in expected and expected["codes"] == CODES
    assert not data["sync"] and all(data["calendar"])
    assert all(entry == ("000300.SH", DAYS[2:], False) for entry in data["index"])


@pytest.mark.parametrize(("command", "summary"), [
    ("program", True), ("program", False), ("trend", True), ("trend", False),
])
def test_reuses_real_cli_exports_including_earlier_path_summaries(data, command, summary):
    flags = ["--summary"] if summary else ["--format", "json"]
    if command == "program":
        source = _cli("program", "-", *flags, stdin=json.dumps({
            "universe": "codes", "codes": CODES, "event": "close > open",
            "as_of": str(EVENT), "paths": {"windows": [1]},
        }))
        for item in source["summaries"]:
            for key in ("next_open", "gap", "max_drawdown", "excess", "return_p10_pct", "return_p90_pct"):
                item.pop(key)
        if not summary:
            inconsistent = {**source, "matched_codes": ["000002"]}
            with pytest.raises(ValueError, match="不一致"):
                source_matches(json.dumps(inconsistent).encode())
            source.pop("matched_codes")  # Web 和 Python 输出直接使用 current。
    else:
        source = _cli("trend", "--codes", ",".join(CODES), "--where", "body_pct:gt:0",
                      "--as-of", str(EVENT), *flags)
    raw = json.dumps(source)
    event_date, codes = source_matches(raw.encode())
    assert event_date == EVENT and set(codes) == {"000001", "000002"}
    followed = _cli("follow", "-", "--as-of", str(DAYS[3]), "--sync", stdin=raw)
    assert followed["codes"] == codes and followed["as_of"] == str(DAYS[3])
    assert followed["windows"] == [1, 3, 5, 10, 20]
    assert followed["summaries"][0]["complete"] == followed["summaries"][1]["pending"] == 2
    assert data["sync"] == [DAYS[2:4]]


@pytest.mark.parametrize("args", [
    ["--windows", "1,,5"], ["--windows", "0"], ["--windows", "121"],
    ["--windows", "1,2,3,4,5,6,7,8,9"], ["--benchmark", "private-value"],
    ["--fall-pct", "100"], ["--rise-pct", "-1"], ["--as-of", str(DAYS[1])],
])
def test_bad_options_are_rejected_before_reading_market_data(data, args):
    result = CliRunner().invoke(app, ["follow", "-", "--sync", *args], input=json.dumps(_saved()))
    assert result.exit_code == 2 and json.loads(result.stdout)["error"]["code"] == "invalid_params"
    assert "private-value" not in result.stdout and not data["calendar"] and not data["sync"]


def test_invalid_results_do_not_echo_input_or_reload_any_market_scope(data):
    source = _saved()
    invalid = [
        {"secret": "private-info"}, {"matched_codes": CODES}, {**source, "matched_codes": []},
        {**source, "matched_codes": ["000001"] * 3}, {**source, "matched_codes": ["bad", *CODES[1:]]},
        {key: value for key, value in source.items() if key != "matched_codes"},
        {**source, "as_of": "private-date"}, {**source, "first_date": str(DAYS[-1])},
        {**source, "coverage": {**source["coverage"], "matched": 1}},
    ]
    for raw in ["not-json-private", *map(json.dumps, invalid)]:
        response = CliRunner().invoke(app, ["follow", "-", "--sync"], input=raw)
        assert response.exit_code == 2 and "private" not in response.stdout
    response = CliRunner().invoke(app, ["follow", "/missing/private-result.json"])
    assert response.exit_code == 2 and "private" not in response.stdout
    assert not data["calendar"] and not data["sync"]


def test_dates_and_single_day_pending_are_checked_against_market_calendar(data, monkeypatch):
    same = run_follow(FollowRequest(codes=CODES, event_date=EVENT, as_of=EVENT))
    assert all(item.pending == 2 and item.complete == 0 for item in same.summaries)
    with pytest.raises(ValueError, match="交易日"):
        run_follow(FollowRequest(codes=CODES, event_date=DAYS[0] - timedelta(days=1)))
    long = pd.bdate_range("2024-01-02", periods=253).date.tolist()
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda *a, **kw: (long, long[-1]))
    with pytest.raises(ValueError, match="252"):
        run_follow(FollowRequest(codes=CODES, event_date=long[0]))


def test_follow_is_not_limited_to_the_program_detail_page(data):
    codes = [f"{i:06}" for i in range(1, 205)]
    result = run_follow(FollowRequest(codes=codes, event_date=EVENT, windows=[1]))
    assert result.coverage.evaluated == 203
    assert len(result.rows) == 204 and result.rows[-1].paths[0].status == "complete"
    assert result.summaries[0].total == 203


def test_mcp_follow_accepts_only_explicit_codes_and_date(data):
    schema = server.TOOLS["kan_follow"].input_schema
    assert set(schema["required"]) == {"codes", "event_date"}
    assert not schema["additionalProperties"] and "file" not in schema["properties"]
    payload = {"codes": CODES, "event_date": str(EVENT)}
    for patch in ({"codes": []}, {"codes": ["000001"] * 2}, {"sync": "true"}, {"file": "private-file"}):
        response = _mcp("kan_follow", {**payload, **patch})
        assert response["error"] and "private-file" not in str(response)
    assert not data["calendar"]
    assert _mcp("kan_follow", {**payload, "sync": True})["result"]["structuredContent"]["codes"] == CODES
    assert data["sync"] == [DAYS[2:]]


def test_mcp_plan_reads_local_requirements_without_running_program(data, monkeypatch):
    monkeypatch.setattr(programs, "run_program", lambda *_a, **_kw: pytest.fail("unexpected run"))
    payload = {"program": {"event": "close > 0", "lookback_days": 2}, "plan": True}
    response = _mcp("kan_program", payload)["result"]["structuredContent"]
    assert response["as_of"] == str(DAYS[-1]) and response["sample_days"] == 2
    assert response["sources"][0]["source"] == "daily+adj_factor"
    for flag in ("check", "summary", "counts_only", "sync"):
        assert _mcp("kan_program", {**payload, flag: True})["error"]
    assert data["calendar"] == [True] and not data["sync"]


def test_etf_benchmark_identity_is_preserved_in_cli_and_mcp(data):
    raw = json.dumps(_saved())
    args = {"event_date": str(EVENT), "codes": CODES, "benchmark": "ETF:510300.SH"}
    full = _cli("follow", "-", "--benchmark", args["benchmark"], stdin=raw)
    assert full == _mcp("kan_follow", args)["result"]["structuredContent"]
    assert full["benchmark"] == "ETF:510300.SH"
    assert full["summaries"][0]["excess"]["count"] == 2
    assert data["index"] == [("ETF:510300.SH", DAYS[2:], False)] * 2


def _group_result(command, mode, *, no_main_hits=False):
    common = {"universe": "codes", "codes": CODES, "as_of": str(EVENT)}
    if command == "program":
        request = {
            **common, "metrics": {"change": {"field": "change_pct"}},
            "rules": {"较快": "change > 2", "较慢": "change < 2", "空组": "change > 8"},
            "event": "空组" if no_main_hits else "较慢",
            "analysis": {"compare": ["较快", "较慢", "空组"]},
        }
    else:
        request = {
            **common, "compare_to": "previous_session",
            "variants": [
                {"name": "较快", "conditions": [
                    {"field": "change_pct", "operator": "gt", "value": 2},
                    {"field": "body_pct", "operator": "gt", "value": 0},
                ]},
                {"name": "较慢", "conditions": [{"field": "change_pct", "operator": "lt", "value": 2}]},
                {"name": "空组", "conditions": [{"field": "change_pct", "operator": "gt", "value": 8}]},
            ],
        }
    flags = {"summary": ["--summary"], "counts": ["--counts-only"]}.get(mode, [])
    result = _cli(command, "-", *flags, stdin=json.dumps(request))
    if mode == "web":
        result.pop("matched_codes")  # Web 下载保留 current，命中对照组在 analysis.comparisons。
    return result


@pytest.mark.parametrize(("command", "mode"), [
    ("program", "full"), ("program", "summary"), ("program", "web"),
    ("experiment", "full"), ("experiment", "summary"),
])
def test_named_group_flows_to_follow_trend_and_program(data, tmp_path, command, mode):
    source = _group_result(command, mode)
    raw = json.dumps(source, ensure_ascii=False)
    path = tmp_path / "private-comparison.json"
    path.write_text(raw, encoding="utf-8-sig")
    if command == "program":
        assert source_matches(raw.encode()) == (EVENT, ["000001"])
    else:
        with pytest.raises(ValueError, match="--from-group"):
            source_matches(raw.encode())
        if mode == "full":
            assert source["variants"][0]["near_miss"] == 1
    assert source_matches(raw.encode(), group="较快") == (EVENT, ["000002"])
    assert source_matches(raw.encode(), group="较慢") == (EVENT, ["000001"])
    report = _cli("follow", "-", "--from-group", "较快", "--summary", stdin=raw)
    assert report["codes"] == ["000002"] and report["event_date"] == str(EVENT)
    trend = _cli("trend", "--from-result", "-", "--from-group", "较快", "--show", "body_pct", "--summary", stdin=raw)
    assert trend["query"]["codes"] == ["000002"] and trend["as_of"] == str(DAYS[-1])
    checked = _cli("program", "-", "--from-result", str(path), "--from-group", "较快", "--check",
                   stdin='{"event":"close > 0"}')
    assert checked["program"]["codes"] == ["000002"] and checked["program"]["as_of"] is None
    assert path.name not in str(checked)


@pytest.mark.parametrize("mode", ["web", "summary"])
def test_valid_comparison_members_can_be_used_when_main_event_has_no_hits(data, mode):
    source = _group_result("program", mode, no_main_hits=True)
    raw = json.dumps(source).encode()
    with pytest.raises(ValueError, match="没有命中"):
        source_matches(raw)
    assert source_matches(raw, group="较快") == (EVENT, ["000002"])


@pytest.mark.parametrize("command", ["program", "experiment"])
def test_reject_empty_unknown_duplicate_and_inconsistent_groups_or_counts(data, command):
    counted = _group_result(command, "counts")
    with pytest.raises(ValueError):
        source_matches(json.dumps(counted).encode(), group="较快")
    source = _group_result(command, "summary")
    groups = source["analysis"]["comparisons"] if command == "program" else source["variants"]
    original = groups[0]
    for group in ("", "  ", "空组", "private-unknown-group"):
        with pytest.raises(ValueError) as error:
            source_matches(json.dumps(source).encode(), group=group)
        assert "private-" not in str(error.value)
    for changed in (
        {**original, "name": "较慢"}, {**original, "matched_codes": []},
        {**original, "matched_codes": ["000001"]}, {**original, "matched_codes": ["000002", "000002"]},
        {**original, "coverage": {**original["coverage"], "matched": 0}},
        {key: value for key, value in original.items() if key != "matched_codes"},
    ):
        groups[0] = changed
        with pytest.raises(ValueError):
            source_matches(json.dumps(source).encode(), group="较慢" if changed["name"] == "较慢" else "较快")


def test_full_group_members_and_dates_must_agree_with_the_original_scope(data):
    web = _group_result("program", "web")
    web["analysis"]["comparisons"][0]["matched_codes"] = ["999999"]
    wrong_rule = _group_result("program", "web")
    wrong_rule["current"][0]["values"]["较快"] = True
    wrong_check = _group_result("experiment", "full")
    matched = next(row for row in wrong_check["rows"] if row["symbol"] == "000002")
    matched["outcomes"][0]["current"]["conditions"][0]["matched"] = False
    experiment = _group_result("experiment", "full")
    for bad in (
        web, wrong_rule, wrong_check, {**experiment, "union_codes": ["000001", "000003"]},
        {**experiment, "as_of": str(DAYS[-1])}, {**experiment, "rows": []},
        {**experiment, "rows": [*experiment["rows"], experiment["rows"][0]]},
    ):
        with pytest.raises(ValueError, match="不一致"):
            source_matches(json.dumps(bad).encode(), group="较快")


def test_from_group_requires_one_group_and_an_applicable_source(data):
    result = _group_result("program", "summary")
    for args in (
        ["follow", "-", "--from-group", "较快", "--from-group", "较慢"],
        ["trend", "--from-group", "较快", "--codes", "000001", "--summary", "--browse"],
        ["program", "-", "--from-group", "较快", "--check"],
    ):
        bad = CliRunner().invoke(app, args, input=json.dumps(result))
        assert bad.exit_code and "--from-group" in json.loads(bad.stdout)["error"]["message"]
    trend = _cli("trend", "--codes", "000001", "--summary", "--browse")
    with pytest.raises(ValueError, match="--from-group"):
        source_matches(json.dumps(trend).encode(), group="较快")
