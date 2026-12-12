"""历史名册的时点、完整性、分页边界和本机复现。"""
from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from kan.data import historical_scope as history
from kan.domain.historical_scope import HistoricalScopeOptions
from kan.domain.programs import ResearchProgram

DAYS = [date(2025, 4, n) for n in [7, 8, 9, 10]]


def program(**kwargs):
    return ResearchProgram.model_validate({"historical_scope": {}, "event": "close > open", **kwargs})


def test_inline_periods_are_inclusive_and_scope_filters_apply_each_day(monkeypatch):
    monkeypatch.setattr(history, "_read", lambda *_: pytest.fail("导入的完整名册不能查询本机或网络"))
    periods = [
        {"code": "600002", "name": "样本乙", "start": DAYS[1]},
        {"code": "000001", "name": "ST样本", "industry": "化工", "start": DAYS[2]},
        {"code": "000001", "name": "样本甲", "industry": "金融", "start": DAYS[0], "end": DAYS[1]},
        {"code": "300001", "name": "样本丙", "start": DAYS[0]},
    ]
    q = program(historical_scope={"periods": periods}, boards=["main"], exclude_st=True)
    assert not history.plan_historical_scope(q, DAYS)[0].missing_dates
    scope = history.resolve_historical_scope(q, DAYS, sync=True)
    assert scope.codes == ["000001", "600002"]
    assert scope.active.tolist() == [[True, True, False, False], [False, True, True, True]]
    assert scope.excluded_st == 1
    q = program(historical_scope={"periods": periods}, universe="codes", codes=["000001"], industries=["化工"])
    scope = history.resolve_historical_scope(q, DAYS, sync=False)
    assert scope.active.tolist() == [[False, False, True, True]]
    assert scope.industries[0].tolist() == ["金融", "金融", "化工", "化工"]
    assert scope.names[0].tolist() == ["样本甲", "样本甲", "ST样本", "ST样本"]
    q.industries = ["未分类"]
    assert history.resolve_historical_scope(q, DAYS, sync=False).active.shape == (0, 4)


def test_periods_reject_overlaps_invalid_dates_or_empty_rosters():
    row = {"code": "000001", "name": "样本", "start": DAYS[1], "end": DAYS[2]}
    for rows in ([], [row, {**row, "start": DAYS[2]}], [{**row, "end": DAYS[0]}], [{**row, "code": "00001"}]):
        with pytest.raises(ValidationError):
            HistoricalScopeOptions.model_validate({"periods": rows})
    with pytest.raises(ValidationError):
        program(universe="personal")


def snapshot():
    return pd.DataFrame([
        {"ts_code": "000001.SZ", "list_status": "D", "list_date": "20110101", "delist_date": "20250409"},
        {"ts_code": "600002.SH", "list_status": "L", "list_date": "20250408"},
        {"ts_code": "000001.SZ", "name": "旧名", "start_date": "20250401", "end_date": "20250408"},
        {"ts_code": "600002.SH", "name": "新名", "start_date": "20250408", "ann_date": "20250409"},
        {"ts_code": "600002.SH", "name": "冲突名", "start_date": "20250410"},
        {"ts_code": "000001.SZ", "l1_name": "金融", "in_date": "20250407", "out_date": "20250407"},
        {"ts_code": "600002.SH", "l1_name": "化工", "in_date": "20250408", "out_date": "20250409"},
        {"ts_code": "600002.SH", "l1_name": "电子", "in_date": "20250410"},
    ]).assign(through="2025-04-10")


def test_snapshot_sync_replay_honors_lifetime_and_announcement_date(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(history, "_download", snapshot)
    q = program()
    assert history.plan_historical_scope(q, DAYS)[0].missing_dates == DAYS
    with pytest.raises(ValueError, match="截止日"):
        history.resolve_historical_scope(q, DAYS, sync=False)
    scope = history.resolve_historical_scope(q, DAYS, sync=True)
    assert scope.codes == ["000001", "600002"]
    assert scope.active.tolist() == [[True, True, False, False], [False, True, True, True]]
    assert scope.names[1].tolist() == ["600002", "600002", "新名", "600002"]
    assert scope.industries.tolist() == [["金融", None, None, None], [None, "化工", "化工", "电子"]]
    assert any("2 个上市股票日缺少明确历史简称" in w for w in scope.warnings)
    monkeypatch.setattr(history, "_download", lambda: pytest.fail("离线运行不更新缓存"))
    later = date(2025, 4, 11)
    assert history.plan_historical_scope(q, [*DAYS, later])[0].missing_dates == [later]
    replay = history.resolve_historical_scope(program(exclude_st=True), DAYS, sync=False)
    assert replay.active.tolist() == [[True, True, False, False], [False, False, True, False]]
    assert not replay.excluded_st


def test_paging_restarts_last_name_change_date_and_rejects_stalled_sources(monkeypatch):
    monkeypatch.setattr(history, "_PAGE", 3)
    items = [
        ["000001.SZ", "20250408", None, "甲", None],
        ["000002.SZ", "20250407", None, "乙", None],
        ["000003.SZ", "20250407", None, "丙", None],
        ["000004.SZ", "20250407", None, "丁", None],
    ]
    calls = []

    def post(endpoint, token, api_name, params, fields, **kwargs):
        start = params["offset"]
        calls.append(start)
        # 同一天的名称随分页顺序发生变化。普通 offset 会漏掉丁。
        rows = items[:3] if not start else list(reversed(items[start:]))
        return {"items": rows, "fields": fields.split(","), "has_more": start == 0 or len(rows) == 3}, None

    monkeypatch.setattr(history.tushare, "_post_tushare_api", post)
    with pytest.raises(ValueError, match="分页未前进"):
        history._fetch("namechange", "", "")
    assert calls == [0, 1]
    calls.clear()
    items[1][1] = "20250408"
    result = history._fetch("namechange", "", "")
    assert calls == [0, 2]
    assert set(result.name) == {"甲", "乙", "丙", "丁"}
