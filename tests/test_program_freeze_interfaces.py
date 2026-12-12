"""固定范围产物可直接在 CLI、MCP 与 Python 间传递。"""

import json
from datetime import date

import pytest
from typer.testing import CliRunner

from kan.api import ResearchProgram, freeze_program_scope
from kan.cli import app
from kan.mcp import server
from kan.service import programs, trend_search

DAY = date(2026, 1, 9)
PROGRAM = {"event": "close > open"}


def _cli(*args, stdin=PROGRAM, code=0):
    result = CliRunner().invoke(app, ["program", *args], input=json.dumps(stdin))
    assert result.exit_code == code, result.exception
    return json.loads(result.stdout)


def _mcp(**options):
    return server._handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "kan_program", "arguments": options},
    })


@pytest.fixture
def directory(monkeypatch):
    names = {f"{i:06}": f"样本{i}" for i in range(1, 5601)}

    def calendar(day, *, cache_only):
        assert cache_only
        return [DAY], day or DAY

    def members(universe, codes):
        return [(code, names[code]) for code in (codes or names)]

    monkeypatch.setattr(programs.study, "resolve_market_calendar", calendar)
    monkeypatch.setattr(trend_search, "resolve_study_members", members)
    monkeypatch.setattr(trend_search, "_industries", lambda: {"000001": "行业甲"})
    monkeypatch.setattr(programs, "run_program", lambda *_a, **_k: pytest.fail("unexpected run"))
    return names


def test_full_directory_json_round_trip(directory, tmp_path):
    tool = next(t for t in server._tool_list() if t["name"] == "kan_program")
    assert tool["inputSchema"]["properties"]["freeze_scope"]["default"] is False
    assert "freeze_scope" in tool["description"]
    py = freeze_program_scope(ResearchProgram.model_validate(PROGRAM))
    frozen = _cli("-", "--freeze-scope")
    assert frozen["as_of"] == str(DAY)
    members = frozen["frozen_scope"]["members"]
    assert len(members) == len(directory)
    assert members["000001"] == ["样本1", "行业甲"]
    assert members["005600"] == ["样本5600", None]
    assert ResearchProgram.model_validate(frozen).frozen_scope.members == py.frozen_scope.members
    assert _mcp(program=frozen, check=True)["result"]["structuredContent"]["program"] == frozen

    result = _mcp(program=PROGRAM, freeze_scope=True)["result"]
    payload = result["structuredContent"]
    assert payload == json.loads(result["content"][0]["text"])
    assert payload["frozen_scope"]["members"] == members
    path = tmp_path / "frozen.json"
    path.write_text(result["content"][0]["text"], encoding="utf-8-sig")
    assert _cli(str(path), "--check")["program"] == payload
    blocked = _cli(str(path), "--from-result", "-", code=2)
    assert "frozen_scope" in str(blocked) and "005600" not in str(blocked)


def test_freeze_after_selecting_previous_matches(directory, tmp_path):
    path = tmp_path / "query.json"
    path.write_text(json.dumps(PROGRAM), encoding="utf-8")
    previous = {
        "as_of": "2026-01-08", "first_date": "2026-01-08", "matched_codes": ["000001"],
        "coverage": {
            "total": 3, "evaluated": 3, "matched": 1, "missing": 0, "excluded_st": 0,
            "historical_total": 3, "historical_evaluated": 3, "historical_matched": 1, "events": 1,
        },
        "summaries": [], "warnings": [],
    }
    frozen = _cli(str(path), "--from-result", "-", "--freeze-scope", stdin=previous)
    assert frozen["universe"] == "codes" and frozen["codes"] == ["000001"]
    assert frozen["as_of"] == str(DAY)
    assert frozen["frozen_scope"]["members"] == {"000001": ["样本1", "行业甲"]}
    frozen["frozen_scope"]["members"]["000001"] = ["private-name"]
    cli = _cli("-", "--check", stdin=frozen, code=2)
    mcp = _mcp(program=frozen, check=True)["error"]
    for failure in (cli, mcp):
        assert "frozen_scope.members" in str(failure)
        assert "000001" not in str(failure) and "private-name" not in str(failure)


def test_freeze_rejects_incompatible_modes_before_reading_market_data(monkeypatch, tmp_path):
    monkeypatch.setattr(programs, "freeze_program_scope", lambda _: pytest.fail("unexpected freeze"))
    for flag in ("check", "plan", "sync", "summary", "counts_only"):
        assert not _cli("-", "--freeze-scope", "--" + flag.replace("_", "-"), code=2)["ok"]
        assert "freeze_scope" in _mcp(program=PROGRAM, freeze_scope=True, **{flag: True})["error"]["message"]
    assert not _cli("--example", "peers", "--freeze-scope", code=2)["ok"]
    path = tmp_path / "events.jsonl"
    assert not _cli("-", "--freeze-scope", "--events-jsonl", str(path), code=2)["ok"]
    assert not path.exists()
    assert "error" in _mcp(program=PROGRAM, freeze_scope="true")


def test_directory_errors_reach_both_callers(monkeypatch):
    def missing(_program):
        raise ValueError("本机缺少完整上市股票名单")

    monkeypatch.setattr(programs, "freeze_program_scope", missing)
    cli = _cli("-", "--freeze-scope", code=1)
    assert not cli["ok"] and "本机缺少完整上市股票名单" in str(cli)
    assert "本机缺少完整上市股票名单" in _mcp(program=PROGRAM, freeze_scope=True)["error"]["message"]
