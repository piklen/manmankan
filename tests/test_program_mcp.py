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


def test_specialist_catalog_can_be_read_without_the_whole_program():
    trace = _content(catalog="trace")
    assert trace["title"] == "AuditTraceQuery"
    assert "outcome" in trace["properties"] and "program" not in trace["properties"]
    assert _call(catalog="trace", program=PROGRAM)["error"]
    assert _content(catalog="timeline")["type"] == "boolean"


def test_program_discovery_and_check_do_not_request_data(monkeypatch):
    monkeypatch.setattr(programs, "run_program", lambda *_a, **_kw: pytest.fail("unexpected run"))
    tool = next(item for item in server._tool_list() if item["name"] == "kan_program")
    schema = tool["inputSchema"]
    assert not schema.get("required") and not schema["additionalProperties"]
    for field in ("check", "sync", "summary", "counts_only"):
        assert schema["properties"][field]["default"] is False
    catalog = _content()
    assert catalog == programs.program_catalog()
    assert catalog["examples"] and catalog["functions"] and catalog["schema"]
    checked = _content(program=PROGRAM, check=True)
    assert checked == {
        "valid": True,
        "program": programs.ResearchProgram.model_validate(PROGRAM).model_dump(mode="json"),
    }
    assert checked["program"]["paths"]["windows"] == [5, 1]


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
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", fetched.append)

    full = _content(program=PROGRAM)
    assert full["matched_codes"] == ["000001"] and full["coverage"]["events"] == 2
    assert full["summaries"][0]["pending"] == 2
    assert full["summaries"][1]["complete"] == 1
    assert full["events"][1]["paths"][1]["fall"]["return_pct"] == -10
    summary = _content(program=PROGRAM, summary=True)
    assert summary["matched_codes"] == full["matched_codes"]
    assert summary["summaries"] == full["summaries"] and "events" not in summary
    counts = _content(program=PROGRAM, counts_only=True)
    assert "000001" not in str(counts) and counts["summaries"] == summary["summaries"]
    assert _content(program=PROGRAM, summary=True, counts_only=True) == counts
    assert reads == [True] * 4 and not fetched
    assert _content(program=PROGRAM, sync=True) == full
    assert not reads[-1] and fetched == [days]


@pytest.mark.parametrize("payload", [
    {"sync": True}, {"program": "private-path"}, {"program": PROGRAM, "sync": "true"},
    {"program": PROGRAM, "summary": 1}, {"program": PROGRAM, "other": "private-section"},
    {"program": {**PROGRAM, "metrics": "private-input"}, "check": True},
    {"program": PROGRAM, "check": True, "sync": True},
    {"program": PROGRAM, "check": True, "summary": True},
    {"program": PROGRAM, "check": True, "counts_only": True},
])
def test_bad_program_call_does_not_run_or_echo_private_inputs(monkeypatch, payload):
    monkeypatch.setattr(programs, "run_program", lambda *_a, **_kw: pytest.fail("unexpected run"))
    response = _call(**payload)
    assert response["error"]["code"] == -32603
    assert "private-" not in str(response) and "000001" not in str(response)
