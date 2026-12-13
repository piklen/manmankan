"""同一组行情下，目录更新只能改变未固定范围的研究。"""

from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from kan.service import market_study as study
from kan.service import programs, trend_search
from kan.service.programs import ResearchProgram, freeze_program_scope, run_program

DAYS = [date(2026, 5, 6), date(2026, 5, 7)]


@pytest.fixture
def directory(monkeypatch):
    names = {"000001": "样本甲", "000002": "样本乙", "000003": "ST样本丙"}
    industries = dict.fromkeys(names, "行业甲")
    monkeypatch.setattr(trend_search, "resolve_study_members", lambda *_: list(names.items()))
    monkeypatch.setattr(trend_search, "_industries", lambda: industries)
    monkeypatch.setattr(study, "resolve_market_calendar", lambda day, **_: (DAYS, day or DAYS[-1]))
    return names, industries


def test_json_replay_keeps_members_industry_denominators_and_groups(directory, monkeypatch):
    names, industries = directory

    def reader(codes, days):
        def read(code):
            return pd.DataFrame({
                "date": days, "open": 10, "high": 11, "low": 9, "volume": 100,
                "close": 11 if code == "000001" else 9,
            })
        return read

    monkeypatch.setattr(study, "cached_history_reader", reader)
    request = ResearchProgram.model_validate({
        "exclude_st": True, "lookback_days": 2, "sample_policy": "every",
        "rules": {"占比": "industry_share(close > open)", "半数": "占比 == 50"},
        "event": "半数 and close > open",
        "analysis": {"breakdown": "industry", "compare": ["半数"]},
    })
    before = run_program(request)
    locked = freeze_program_scope(request)
    assert request.as_of is None and request.frozen_scope is None
    assert locked.as_of == DAYS[-1]
    saved = locked.model_dump_json()

    names.update({"000001": "更名甲", "000003": "样本丙"})
    industries.update({"000002": "行业乙", "000003": "行业乙"})
    changed = run_program(request)
    assert changed.coverage.total == 3 and changed.coverage.events == 0

    def forbidden(*_):
        pytest.fail("固定范围后不得读取或刷新当前目录")

    monkeypatch.setattr(study, "refresh_market_directory", forbidden)
    monkeypatch.setattr(programs, "_trend_scope", forbidden)
    fetched = []
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", lambda days, **kw: fetched.append(days))
    restored = ResearchProgram.model_validate_json(saved)
    replay = run_program(restored, sync=True)
    assert fetched == [DAYS]
    assert replay.scope_codes == ["000001", "000002"]
    assert replay.coverage == before.coverage and replay.coverage.excluded_st == 1
    assert replay.current == before.current and replay.current[0].name == "样本甲"
    assert replay.current[0].peer_counts == {"industry_share(close > open)": 2}
    assert replay.events == before.events and replay.analysis == before.analysis
    assert [(g.name, g.events) for g in replay.analysis.groups] == [("行业甲", 2)]

    revised = ResearchProgram.model_validate({**restored.model_dump(), "event": "close < open", "as_of": DAYS[0]})
    other = run_program(revised)
    assert other.as_of == DAYS[0] and [r.symbol for r in other.current] == ["000002"]


def test_frozen_program_rejects_conflicting_selections_and_empty_scope(directory):
    request = ResearchProgram(event="close > open", exclude_st=True)
    locked = freeze_program_scope(request)
    with pytest.raises(ValueError):
        freeze_program_scope(locked)
    payload = locked.model_dump(mode="json")
    for change in (
        {"universe": "personal"}, {"universe": "codes", "codes": ["000001"]},
        {"boards": ["star"]}, {"industries": ["行业乙"]}, {"exclude_st": False}, {"as_of": None},
    ):
        with pytest.raises(ValidationError):
            ResearchProgram.model_validate({**payload, **change})
    for members in ({}, {"001": ["样本甲", None]}, {"000003": ["ST样本丙", "行业甲"]}):
        with pytest.raises(ValidationError):
            ResearchProgram.model_validate({**payload, "frozen_scope": {**payload["frozen_scope"], "members": members}})
    with pytest.raises(ValueError):
        freeze_program_scope(ResearchProgram(event="close > open", industries=["行业乙"]))
