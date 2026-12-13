"""MCP 用同一研究对象校验和执行，空调用只取目录。"""

import json

import pandas as pd
import pytest

from kan.mcp import server
from kan.service import programs

PROGRAM = {
    "universe": "codes", "codes": ["000001"],
    "metrics": {"daily": {"field": "change_pct"}}, "event": "daily > 0",
    "as_of": "2026-01-09", "paths": {"windows": [5, 1, 5], "fall_pct": 3},
}


def _call(**args):
    return server._handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "kan_program", "arguments": args},
    })


def _content(**args):
    response = _call(**args)
    assert "error" not in response, response
    result = response["result"]
    assert not result["isError"]
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


def test_guide_example_and_repair_without_market_access(monkeypatch):
    monkeypatch.setattr(programs, "run_program", lambda *_a, **_kw: pytest.fail("unexpected run"))
    assert _content(**_content()["example"])["valid"]
    assert "outcome" in _content(catalog="trace")["properties"]
    error = _call(program={"event": "change_pct > 0"}, view="check")["error"]
    assert error["data"]["field"] == "event" and "change_pct" in error["data"]["hint"]
    error = _call(program={"event": "close > open", "private-note": "private-value"})["error"]
    assert error["code"] == -32602 and "private-" not in str(error)


def test_program_runs_the_same_local_history_in_each_output_mode(monkeypatch):
    days = pd.bdate_range("2026-01-05", periods=5).date.tolist()
    prices = [10, 9, 10, 9, 10]
    frame = programs.study.prepare_history(pd.DataFrame({
        "date": days, "open": prices, "high": prices, "low": prices, "close": prices,
    }), days)
    fetched, reads = [], []

    def calendar(cutoff, *, cache_only):
        assert cutoff == days[-1]
        reads.append(cache_only)
        return days, cutoff

    monkeypatch.setattr(programs.study, "resolve_market_calendar", calendar)
    monkeypatch.setattr(programs, "_trend_scope", lambda _: ([("000001", "样本")], {}, [], 0))
    monkeypatch.setattr(programs.study, "cached_history_reader", lambda *_: lambda _: frame)
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda days, **kw: fetched.append(days))

    full = _content(program=PROGRAM, view="full")
    assert full["matched_codes"] == ["000001"] and full["coverage"]["events"] == 2
    assert full["summaries"][0]["pending"] == 2
    assert full["summaries"][1]["complete"] == 1
    assert full["events"][1]["paths"][1]["fall"]["return_pct"] == -10
    summary = _content(program=PROGRAM, view="summary")
    assert summary["matched_codes"] == full["matched_codes"]
    assert summary["summaries"] == full["summaries"] and "events" not in summary
    counts = _content(program=PROGRAM, view="counts")
    assert "000001" not in str(counts) and counts["summaries"] == summary["summaries"]
    assert reads == [True] * 3 and not fetched
    assert _content(program=PROGRAM, view="full", sync=True) == full
    assert not reads[-1] and fetched == [days]
