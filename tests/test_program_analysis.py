"""合成小样本覆盖同一面板的对照、采样、分组、完整导出与逐股核查。"""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from typer.testing import CliRunner

from kan.api import ResearchProgram, plan_program, run_program
from kan.cli import app
from kan.data import index_history
from kan.service import market_study as study
from kan.service import programs
from kan.web.app import create_app

DAYS = [date(2026, 4, 29), date(2026, 4, 30), date(2026, 5, 6), date(2026, 5, 7), date(2026, 5, 8)]
CODES = ["000001", "000002", "000003"]
CASE = {
    "rules": {"上界": "close >= 12", "下界": "close >= 10", "量": "volume"},
    "event": "下界", "lookback_days": 4, "paths": {"windows": [1, 3]},
    "analysis": {
        "compare": ["上界", "下界"], "common_windows": True,
        "breakdown": {"metric": "量", "cuts": [10, 20]}, "explain": [*CODES, "000004"],
    },
    "detail_limit": 1,
}


@pytest.fixture
def market(monkeypatch):
    values = [[9, 10, 12, 11, 12], [9, 11, 9, 10, 9], [9, 11, 9, 9, np.nan]]
    frames = {}
    for i, symbol in enumerate(CODES):
        prices = values[i]
        volume = [[5, 5, 10, 30, 30], [10, 10, 10, 20, 20], [np.nan] * 5][i]
        frames[symbol] = pd.DataFrame({
            "date": DAYS, "open": prices, "high": prices, "low": prices,
            "close": prices, "volume": volume,
        })
    reads = []

    def read(codes, days):
        reads.append((codes, days))
        return lambda symbol: study.prepare_history(frames[symbol], days)

    monkeypatch.setattr(study, "resolve_market_calendar", lambda day, **_: (DAYS, day or DAYS[-1]))
    monkeypatch.setattr(study, "cached_history_reader", read)
    monkeypatch.setattr(programs, "_trend_scope", lambda q: (
        [(code, code + "样本") for code in (q.codes or CODES)], {CODES[0]: "甲", CODES[1]: "乙"}, [], 0,
    ))
    return reads


def test_independent_signals_and_grouping_before_truncation(market):
    events = []
    result = run_program(ResearchProgram.model_validate(CASE), on_event=events.append)
    report = result.analysis
    assert len(market) == 1
    assert result.coverage.events == len(events) == 4
    assert result.coverage.historical_matched == 7
    assert len(result.events) == 1 and result.truncated
    assert result.events[0].date == DAYS[3]
    assert [(s.name, s.events) for s in report.groups] == [
        ("< 10", 1), ("[10, 20)", 1), ("≥ 20", 1), ("缺值", 1),
    ]
    assert [s.complete for s in result.summaries] == [4, 2]
    assert [s.complete for s in report.common_summaries] == [2, 2]
    assert report.common_summaries[0].mean_return_pct == pytest.approx((20 - 200 / 11) / 2)
    first, same = report.comparisons
    assert first.coverage.events == 2 and first.overlap == 1 and first.matched_codes == ["000001"]
    assert same.coverage == result.coverage and same.summaries == result.summaries
    assert [check.matched for check in report.explanations] == [True, False, None, None]
    assert report.explanations[-1].in_scope is False and report.explanations[-2].in_scope
    assert report.explanations[1].values["下界"] is False
    assert report.explanations[2].values["上界"] is None
    counts = programs.program_output(result, counts_only=True)
    assert "explanations" not in counts["analysis"] and "matched_codes" not in str(counts)
    assert all(code not in str(counts) for code in CODES)


@pytest.mark.parametrize(("group", "expected"), [
    ("industry", {"甲": 1, "乙": 2, "未分类": 1}),
    ("date", {"2026-04-30": 3, "2026-05-07": 1}),
    ("month", {"2026-04": 3, "2026-05": 1}),
])
def test_groups_need_no_forward_window_and_can_follow_page_offsets(market, group, expected):
    result = run_program(ResearchProgram.model_validate({
        **CASE, "paths": None, "detail_offset": 2, "analysis": {"breakdown": group},
    }))
    assert {s.name: s.events for s in result.analysis.groups} == expected
    assert result.events[0].symbol == "000002"
    assert result.events[0].date == DAYS[1] and result.events[0].paths == []


@pytest.mark.parametrize(("policy", "events"), [
    ("first", [3, 0, 1, 0]), ("every", [3, 1, 2, 1]), ("non_overlapping", [3, 0, 0, 0]),
])
def test_timeline_counts_all_changes_before_sampling_or_paging(market, policy, events):
    program = ResearchProgram.model_validate({
        **CASE, "sample_policy": policy, "analysis": {"timeline": True},
    })
    assert plan_program(program).sources[0].sessions == 5
    result = run_program(program)
    days = result.analysis.timeline
    assert len(market) == 1
    assert [d.date for d in days] == DAYS[1:]
    assert days[0].previous_date == DAYS[0]
    assert days[0].codes.entered == CODES
    assert days[1].codes.exited == CODES[1:]
    assert days[2].codes.continued == [CODES[0]]
    assert [d.events for d in days] == events
    assert [d.matched for d in days] == [3, 1, 2, 1]
    assert [d.changes.comparable for d in days] == [3, 3, 3, 2]
    assert days[-1].matched_pct == 50 and days[-1].missing == 1
    assert sum(d.events for d in days) == result.coverage.events
    assert len(result.events) == 1
    assert result.analysis.timeline_names == {code: code + "样本" for code in CODES}
    summary = programs.program_output(result, summary=True)
    assert programs.ProgramSummary.model_validate(summary).matched_codes == [CODES[0]]
    assert all("codes" not in d for d in summary["analysis"]["timeline"])
    assert "timeline_names" not in summary["analysis"]
    counts = programs.program_output(result, counts_only=True)
    assert counts["analysis"]["timeline"] == summary["analysis"]["timeline"]
    assert all(code not in json.dumps(counts) for code in CODES)


def test_timeline_flag_preserves_other_analysis_options(market):
    cli = CliRunner().invoke(app, ["program", "-", "--timeline"], input=json.dumps(CASE))
    assert cli.exit_code == 0
    result = json.loads(cli.stdout)
    assert result["program"]["analysis"] == {
        **programs.ResearchProgram.model_validate(CASE).analysis.model_dump(mode="json"), "timeline": True,
    }
    assert len(result["analysis"]["timeline"]) == 4
    assert result["analysis"]["comparisons"][0]["name"] == "上界"


def test_timeline_preserves_unknown_and_ineligible_days(market):
    program = ResearchProgram.model_validate({
        "event": "lag(close, 2) >= 10", "analysis": {"timeline": True, "sample_dates": DAYS[2:4]},
        "lookback_days": 5,
    })
    result = run_program(program)
    days = result.analysis.timeline
    assert days[0].previous_date is days[0].changes is days[0].matched_pct is None
    assert days[2].matched_pct == 0
    assert [d.eligible for d in days] == [False, False, True, True, False]
    assert days[-1].codes.current_unknown == [CODES[2]]
    assert days[-1].codes.exited == [CODES[1]]
    assert days[-1].changes.comparable == 2
    assert sum(d.matched for d in days if d.eligible) == result.coverage.historical_matched


def test_date_filter_does_not_compress_time_or_trigger_first_again(market):
    dates = [DAYS[2], DAYS[3]]
    query = ResearchProgram.model_validate({**CASE, "analysis": {"sample_dates": dates}})
    result = run_program(query)
    assert result.first_date == dates[0] and result.coverage.historical_total == 6
    assert result.coverage.events == 1
    assert result.events[0].date == dates[1] and result.events[0].paths[0].end_date == DAYS[-1]
    assert result.current[0].symbol == CODES[0]
    with pytest.raises(ValueError, match="入样日"):
        run_program(ResearchProgram.model_validate({**CASE, "analysis": {"sample_dates": ["2026-05-01"]}}))
    assert len(market) == 1


@pytest.mark.parametrize("analysis", [
    {"compare": ["no_such_name"]}, {"compare": ["量"]}, {"compare": ["close"]},
    {"breakdown": {"metric": "上界", "cuts": [1]}},
    {"breakdown": {"metric": "close", "cuts": [2, 2]}},
    {"breakdown": {"metric": "close", "cuts": [3, 1]}},
    {"breakdown": {"metric": "close", "cuts": [False]}},
])
def test_invalid_analysis_rejected_before_reading(analysis, market):
    with pytest.raises(ValidationError):
        ResearchProgram.model_validate({**CASE, "analysis": analysis})
    assert not market


def test_cli_exports_all_rows_and_does_not_overwrite(market, tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    args = ["program", "-", "--summary", "--events-jsonl", str(path)]
    runner = CliRunner()
    content = json.dumps(CASE)
    export = runner.invoke(app, args, input=content)
    assert export.exit_code == 0, export.exception
    summary = json.loads(export.stdout)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 4 and "events" not in summary
    assert [item["symbol"] for item in rows] == ["000001", "000002", "000002", "000003"]
    raw = path.read_bytes()
    assert runner.invoke(app, args, input=content).exit_code == 2 and path.read_bytes() == raw
    path.unlink()

    def fail(*_, on_event, **kwargs):
        raise ValueError("sample failure")

    monkeypatch.setattr(programs, "run_program", fail)
    assert runner.invoke(app, args, input=content).exit_code == 1
    assert not list(tmp_path.iterdir())


def test_plan_and_run_use_same_window_and_aligned_etf_denominator(market, monkeypatch, tmp_path):
    monkeypatch.setattr(index_history, "DATA_DIR", tmp_path)
    query = {**CASE, "benchmark": "ETF:510300.SH"}
    for api, key, prices in [("fund_daily", "close", [10, 10, 5, 5, 6]),
                            ("fund_adj", "adj_factor", [1, 1, 2, 2])]:
        pd.DataFrame({
            "trade_date": [d.strftime("%Y%m%d") for d in DAYS[:len(prices)]],
            "ts_code": "510300.SH", key: prices,
        }).to_parquet(tmp_path / f"{api}_510300.SH.parquet")
    program = ResearchProgram.model_validate(query)
    plan = plan_program(program)
    assert not market and plan.sample_days == 4 and plan.metric_bars == 1
    assert plan.sources[-1].missing_dates == [DAYS[-1]]
    client = TestClient(create_app(session_required=False, recover_jobs=False),
                        base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"})
    assert client.post("/api/v1/programs/plan", json=query).json() == plan.model_dump(mode="json")
    assert not market
    result = run_program(program)
    assert market[0][1] == DAYS
    short, long = result.summaries
    assert short.complete == 4 and short.excess.count == 3
    assert long.complete == 2 and long.excess.count == 0
    assert result.analysis.groups[0].summaries[0].excess.mean_pct == pytest.approx(20)
    assert result.analysis.groups[0].summaries[0].mean_return_pct == pytest.approx(20)
    assert result.model_dump(mode="json") == client.post("/api/v1/programs/run", json={"program": query}).json()


def test_web_follow_takes_named_codes_and_original_day_without_reselecting(market):
    client = TestClient(create_app(session_required=False, recover_jobs=False),
                        base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"})
    result = run_program(ResearchProgram.model_validate({**CASE, "as_of": DAYS[2], "lookback_days": 2}))
    summary = programs.program_output(result, summary=True)
    market.clear()
    source = client.post("/api/v1/programs/source", json={"result": summary, "group": "上界"})
    assert source.json() == {"event_date": DAYS[2].isoformat(), "codes": ["000001"]}
    invalid = client.post("/api/v1/programs/source", json={"result": summary, "group": "不存在"})
    assert invalid.status_code == 400 and not market
    tracked = client.post("/api/v1/programs/follow", json={
        "request": {**source.json(), "as_of": DAYS[-1].isoformat(), "windows": [1, 2, 3]},
    }).json()
    assert tracked["event_date"] == DAYS[2].isoformat()
    assert tracked["rows"][0]["symbol"] == CODES[0]
    assert [window["status"] for window in tracked["rows"][0]["paths"]] == ["complete", "complete", "pending"]
    assert "repeat" not in tracked["summaries"][0]



def test_path_benchmark_skips_lookback_warmup_and_dates_after_window(market, monkeypatch):
    def closes(code, dates, *, sync=False):
        assert dates == DAYS[2:4]
        return np.array([101, 102])

    monkeypatch.setattr(index_history, "index_closes", closes)
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda _, **kw: {})
    monkeypatch.setattr(study, "refresh_market_directory", lambda: None)
    query = ResearchProgram.model_validate({
        "event": "lag(close, 2) > 0", "lookback_days": 3, "sample_policy": "every",
        "analysis": {"sample_dates": [DAYS[2]]}, "benchmark": "000300.SH", "paths": {"windows": [1, 3]},
    })
    plan = plan_program(query)
    assert plan.sources[-1].sessions == 2
    result = run_program(query, sync=True)
    assert result.summaries[0].excess.count == 3
    assert (result.summaries[1].pending, result.summaries[1].missing) == (2, 1)
    assert not any("基准" in message for message in result.warnings)


def test_plan_flags_partial_daily_basic_before_sync(market, monkeypatch, tmp_path):
    from kan.data import metrics

    path = tmp_path / "current.parquet"
    path.touch()
    monkeypatch.setattr(metrics, "_metrics_cache_path", lambda _: path)
    monkeypatch.setattr(metrics, "_load_metrics_cache", lambda _: pd.DataFrame({
        "symbol": CODES[:2], "trade_date": ["20260508", "20260507"], "turnover_rate": [1.2, 2.3],
    }))
    p = ResearchProgram.model_validate({
        "event": "x > 0", "metrics": {"x": {"field": "turnover_rate"}},
        "lookback_days": 1, "sample_policy": "every",
    })
    plan = plan_program(p)
    assert plan.sources[-1].missing_dates == [DAYS[-1]]
    assert run_program(p).coverage.matched == 1



@pytest.mark.parametrize("rise", [13, 29])
def test_same_price_change_is_consistent_at_group_boundaries(rise):
    frame = study.prepare_history(pd.DataFrame({
        "date": DAYS[:3], "open": [100, 100, 100],
        "close": [100, 100, 100 + rise], "high": [100, 100, 100 + rise], "low": [100, 100, 100],
    }), DAYS[:3])
    columns = [("change_pct", None), ("body_pct", None), ("prior_high_gap_pct", 2), ("return_pct", 2)]
    result, _ = study.calculate_metrics(frame, columns)
    assert (result.iloc[-1] == rise).all()
