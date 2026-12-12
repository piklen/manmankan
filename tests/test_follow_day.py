"""用逐日导出追踪原名单，包含非入样日、退出现象及范围变化。"""

import json
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from kan.api import ResearchProgram, run_program
from kan.cli import app
from kan.data import ohlc_history
from kan.service import market_study
from kan.service.follow import source_matches
from kan.service.programs import program_output
from kan.web.app import create_app

DAYS = [date(2026, 5, n) for n in (7, 8, 11, 12)]
CODES = ["000001", "000002", "000003", "000004"]


@pytest.fixture
def market(monkeypatch, tmp_path):
    monkeypatch.setattr(ohlc_history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda day, **_: (DAYS, day or DAYS[-1]))
    for day, prices in zip(DAYS, [[11, 9, 10, 11], [11, 11, 9, None], [9, 10, 12, 9], [9, 9, 9, 9]], strict=True):
        td = day.strftime("%Y%m%d")
        pd.DataFrame([
            {"ts_code": f"{code}.SZ", "trade_date": td, "open": value, "high": value, "low": value,
             "close": value, "vol": 100, "adj_factor": 1, "pct_chg": 0, "amount": 1000}
            for code, value in zip(CODES, prices, strict=True) if value is not None
        ]).to_parquet(ohlc_history._facts_path(td))
    return {
        "universe": "codes", "codes": CODES, "event": "close >= 10", "lookback_days": 4,
        "analysis": {"timeline": True, "sample_dates": [DAYS[2]]},
    }


def test_cli_and_web_can_follow_non_sample_date_without_cutoff_matches(market):
    result = run_program(ResearchProgram(**market))
    assert result.coverage.matched == 0
    assert result.first_date == DAYS[2]
    raw = json.dumps(program_output(result))
    assert source_matches(raw.encode(), from_day=DAYS[0]) == (DAYS[0], [CODES[0], CODES[2], CODES[3]])
    for group, expected in [(None, CODES[:2]), ("matched", CODES[:2]), ("entered", CODES[1:2]),
                            ("continued", CODES[:1]), ("exited", CODES[2:3])]:
        assert source_matches(raw.encode(), from_day=DAYS[1], from_change=group) == (DAYS[1], expected)
    cli = CliRunner().invoke(app, [
        "follow", "-", "--from-day", str(DAYS[1]), "--from-change", "exited", "--windows", "1",
    ], input=raw)
    assert cli.exit_code == 0, cli.stdout
    follow = json.loads(cli.stdout)
    assert follow["event_date"] == str(DAYS[1]) and follow["codes"] == CODES[2:3]
    assert follow["rows"][0]["paths"][0]["return_pct"] == pytest.approx(100 / 3)
    client = TestClient(create_app(session_required=False, recover_jobs=False),
                        base_url="http://127.0.0.1", headers={"X-Kan-Web": "1"})
    response = client.post("/api/v1/programs/source", json={
        "result": result.model_dump(mode="json"), "from_day": str(DAYS[1]), "from_change": "entered",
    })
    assert response.json() == {"event_date": str(DAYS[1]), "codes": [CODES[1]]}


def test_historical_changes_preserve_earlier_members_and_exclude_scope_exits(market):
    periods = [{"code": code, "name": "样本", "start": DAYS[0], "end": DAYS[1] if code == CODES[1] else None}
               for code in CODES]
    result = run_program(ResearchProgram(**market, historical_scope={"periods": periods}))
    assert CODES[1] not in result.scope_codes
    raw = result.model_dump_json().encode()
    assert source_matches(raw, from_day=DAYS[1], from_change="entered")[1] == [CODES[1]]
    assert source_matches(raw, from_day=DAYS[2], from_change="exited")[1] == [CODES[0]]


def test_first_visible_day_can_compare_the_previous_session(market):
    market["lookback_days"] = 3
    result = run_program(ResearchProgram(**market))
    raw = result.model_dump_json().encode()
    assert source_matches(raw, from_day=DAYS[1], from_change="entered") == (DAYS[1], [CODES[1]])
    with pytest.raises(ValueError, match="不在"):
        source_matches(raw, from_day=DAYS[0])


def test_rejects_invalid_selections_before_any_sync(market, monkeypatch):
    result = run_program(ResearchProgram(**market))
    raw = result.model_dump_json()
    day = ["--from-day", str(DAYS[1])]
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda *a, **kw: pytest.fail("unexpected run"))
    for flags in (
        [*day, "--from-group", "other"], ["--from-change", "matched"], [*day, "--from-change", "left"],
        ["--from-day", "2026-02-30"], ["--from-day", "2026-05-09"], ["--from-day", str(DAYS[-1])],
        ["--from-day", str(DAYS[0]), "--from-change", "entered"],
    ):
        response = CliRunner().invoke(app, ["follow", "-", "--sync", *flags], input=raw)
        assert response.exit_code == 2 and json.loads(response.stdout)["error"]["code"] == "invalid_params"
    for flags in ({"summary": True}, {"counts_only": True}):
        with pytest.raises(ValueError, match="完整结果"):
            source_matches(json.dumps(program_output(result, **flags)).encode(), from_day=DAYS[1])


def test_corrupt_timeline_cannot_reassign_codes_or_change_the_day(market):
    result = run_program(ResearchProgram(**market))
    for change in (
        {"date": str(DAYS[0])}, {"previous_date": str(DAYS[-1])}, {"matched": 3}, {"missing": 0},
        {"codes": {"entered": [CODES[0]]}}, {"codes": {"entered": [CODES[1], CODES[1]]}},
        {"codes": {"exited": ["999999"]}}, {"codes": {"current_unknown": [CODES[1]]}},
        {"codes": {"continued": [CODES[1]], "entered": [CODES[0]]}},
    ):
        data = program_output(result)
        row = data["analysis"]["timeline"][1]
        for key, value in change.items():
            row[key] = {**row[key], **value} if key == "codes" else value
        with pytest.raises(ValueError, match="不一致"):
            source_matches(json.dumps(data).encode(), from_day=DAYS[1])
