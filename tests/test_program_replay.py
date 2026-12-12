"""同一份研究证据可在本机只读查看，也能按真实截止日复算。"""
import json
import os
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from kan.api import (
    ResearchProgram,
    program_output,
    read_result,
    replay_output,
    result_receipt,
    run_program,
)
from kan.cli import app
from kan.mcp import server
from kan.mcp.research import ResearchSession
from kan.service import programs
from kan.service.local_programs import local_program
from kan.web.app import create_app

DAYS = [date(2026, 6, n) for n in (11, 12, 15, 16)]
CODES = ["000001", "000002", "000003"]
QUERY = {
    "universe": "codes", "codes": CODES, "lookback_days": 3, "sample_policy": "every",
    "event": "close > 0", "rules": {"条件": "close > 15"}, "paths": {"windows": [1]},
    "note": {"question": "假设文本", "revision": "实验一", "counterevidence": "保留反例"},
    "analysis": {"only": True, "sample_dates": ["2026-06-12"],
                 "audit": {"rules": ["条件"], "trace": {"dates": ["2026-06-12"]}},
                 "factors": {"fields": ["close"], "buckets": 3, "daily": True}},
}


@pytest.fixture
def daily(monkeypatch):
    calls = []
    class Daily:
        def __init__(self, symbols, days, *, daily_factors):
            assert daily_factors
            calls.append(days[-1])
            self.days = days

        def get(self, code):
            quotes = {
                "000001": [20., 20., 22., 11.],
                "000002": [17., 17., 17., 17.],
                "000003": [13., 13., 12., 12.],
            }
            rows = []
            for j, day in enumerate(DAYS):
                factor = 2. if day == DAYS[-1] and code == CODES[0] else 1.
                price = quotes[code][j] * factor
                if day in self.days:
                    rows.append({"date": day, "adj_factor": factor, "open": price, "high": price,
                                 "low": price, "close": price, "volume": 1.})
            return pd.DataFrame(rows)

    monkeypatch.setattr("kan.data.ohlc_history.CachedDailyHistory", Daily)
    monkeypatch.setattr(programs, "_trend_scope", lambda _: ([(c, c) for c in CODES], {}, [], 0))
    monkeypatch.setattr(programs.study, "resolve_market_calendar", lambda day, **_: (DAYS, day or DAYS[-2]))
    return calls


def test_later_split_cannot_rewrite_an_earlier_condition_or_rank(daily):
    first, later = [run_program(ResearchProgram.model_validate({**QUERY, "as_of": day})) for day in DAYS[-2:]]
    assert first.analysis.audit.overall.kept == later.analysis.audit.overall.kept == 2
    assert first.analysis.audit.trace.rows[0].values["close"] == later.analysis.audit.trace.rows[0].values["close"] == 20
    assert first.analysis.factors.daily[0].rank_ic == later.analysis.factors.daily[0].rank_ic == 1
    assert later.current[0].close == 11
    assert first.analysis.audit.trace.rows[0].windows[0].return_pct == 10


def test_read_cli_web_mcp_and_rerun_changes(daily, tmp_path):
    runner = CliRunner()
    target = tmp_path / "result.json"
    args = ["program", "-", "--report", "audit", "--save-run", str(target)]
    first = runner.invoke(app, args, input=json.dumps(QUERY))
    assert first.exit_code == 0, first.output
    assert "trace" not in json.loads(first.stdout)["analysis"]["audit"]
    record = json.loads(target.read_text(encoding="utf-8"))
    assert record["program"]["as_of"] is None and record["engine_version"]
    if os.name == "posix":
        assert target.stat().st_mode & 0o777 == 0o600
    assert runner.invoke(app, args, input=json.dumps(QUERY)).exit_code == 2
    result = read_result(record)
    assert result.program.as_of == DAYS[-2]
    assert result.program.note.revision == "实验一"
    assert read_result(program_output(result)) == result
    with TestClient(create_app(session_required=False, recover_jobs=False),
                    base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"}) as client:
        assert client.post("/api/v1/programs/replay", json=record).json() == result.model_dump(mode="json")
        assert client.post("/api/v1/programs/replay", json={**record, "matched_codes": []}).status_code == 400
    via_cli = runner.invoke(app, ["replay", str(target), "--report", "trace"])
    assert json.loads(via_cli.stdout) == program_output(result, report="trace")
    args = {"name": "kan_replay", "arguments": {"record": record, "view": "definition"}}
    response = server._handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": args})
    assert ResearchProgram.model_validate(response["result"]["structuredContent"]) == result.program
    assert daily == [DAYS[-2]]
    receipt = runner.invoke(app, ["replay", str(target), "--verify"])
    assert receipt.exit_code == 0 and json.loads(receipt.stdout)["identical"]
    assert daily == [DAYS[-2]] * 2
    assert replay_output(record) == result_receipt(result)
    record["current"][0]["close"] = 99
    changed = runner.invoke(app, ["replay", "-", "--verify"], input=json.dumps(record))
    assert changed.exit_code == 1 and json.loads(changed.stdout)["changed"] == ["current"]


def test_follow_up_saves_selected_evidence_without_rerun(daily):
    session = ResearchSession(allow_save=True)
    analysis = {**QUERY["analysis"], "audit": {"rules": ["条件"]}}
    key = session.program({"program": {**QUERY, "analysis": analysis}})["run_id"]
    page = session.replay({"run_id": key, "trace": {"status": "removed"}, "send_to_web": True})
    saved = local_program(page["saved"]["id"])
    assert [row.symbol for row in saved.analysis.audit.trace.rows] == ["000003"]
    definition = session.replay({"run_id": key, "view": "definition"})
    assert "trace" not in definition["analysis"]["audit"]
    assert daily == [DAYS[-2]]


def test_bad_records_stop_before_reading_market(daily):
    with pytest.raises(ValueError, match="完整研究结果"):
        read_result({"program": QUERY})
    with pytest.raises(ValueError, match="分别使用"):
        replay_output({}, verify=True, summary=True)
    assert not daily
    original = program_output(run_program(ResearchProgram.model_validate(QUERY)))
    for bad in [
        {"matched_codes": []}, {"scope_codes": [CODES[0]] * 3},
        {"first_date": "2099-01-01"}, {"analysis": None},
    ]:
        with pytest.raises(ValueError):
            read_result({**original, **bad})
    assert len(daily) == 1
