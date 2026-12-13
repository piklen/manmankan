"""以同一批原始截面核对成员变动、环境、参数分割和续查。"""
import json
from datetime import date, timedelta

import pandas as pd
import pytest
from pydantic import ValidationError

from kan.api import ResearchProgram, plan_program, run_program
from kan.data import index_history, ohlc_history
from kan.service import market_study
from kan.service.follow import source_matches
from kan.service.programs import freeze_program_scope, program_output

DAYS = [date(2026, 11, 2) + timedelta(days=i) for i in range(5)]


@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.setattr(ohlc_history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(index_history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda d, **_: (DAYS, d or DAYS[-1]))
    dates = [d.strftime("%Y%m%d") for d in DAYS]
    for j, td in enumerate(dates):
        feed = []
        for code, start, change in [("000001", 10, 2), ("000002", 30, -1), ("000003", 50, 0)]:
            if code == "000002" and j > 2:
                continue
            price = start + j
            feed.append({"ts_code": code+".SZ", "trade_date": td, "open": price, "close": price, "high": price,
                             "low": price, "vol": start, "adj_factor": 1, "pre_close": price - 1, "pct_chg": change, "amount": 100_000})
        pd.DataFrame(feed).to_parquet(ohlc_history._facts_path(td))
    pd.DataFrame({"ts_code": ["000300.SH"]*5, "trade_date": dates, "close": [10, 11, 12, 15, 12]}).to_parquet(
        tmp_path / "index_daily_000300.SH.parquet"
    )
    return {
        "lookback_days": 5, "sample_policy": "every", "paths": {"windows": [1, 2]},
        "historical_scope": {"periods": [
            {"code": "000001", "start": DAYS[0], "end": DAYS[1], "name": "甲", "industry": "同业"},
            {"code": "000001", "start": DAYS[2], "name": "甲新", "industry": "新业"},
            {"code": "000002", "start": DAYS[0], "end": DAYS[2], "name": "乙", "industry": "同业"},
            {"code": "000003", "start": DAYS[1], "name": "丙", "industry": "新业"},
        ]},
    }


def test_scope_changes_preserve_delisted_members_and_original_peer_counts(panel):
    p = ResearchProgram(**panel, rules={"同业": "industry_mean(volume)", "范围": "scope_mean(volume)"},
                        event="close > 0", analysis={"breakdown": "industry", "explain": ["000002"]})
    result = run_program(p)
    assert result.scope_codes == ["000001", "000003"]
    assert list(result.scope_daily.values()) == [2, 3, 3, 2, 2]
    assert result.coverage.historical_total == result.coverage.events == 12
    assert [(g.name, g.events) for g in result.analysis.groups] == [("同业", 5), ("新业", 7)]
    assert not result.analysis.explanations[0].in_scope
    first = {r.date: r for r in result.events if r.symbol == "000001"}
    assert first[DAYS[0]].values == {"同业": 20, "范围": 20}
    assert first[DAYS[2]].values == {"同业": 30, "范围": 30}
    assert first[DAYS[0]].name == "甲" and first[DAYS[2]].name == "甲新"
    assert first[DAYS[2]].peer_counts["industry_mean(volume)"] == 2
    assert next(r for r in result.events if r.symbol == "000002" and r.date == DAYS[2]).paths[0].status == "missing"
    assert source_matches(result.model_dump_json().encode()) == (DAYS[-1], result.scope_codes)
    with pytest.raises(ValueError, match=r"不能.*固定"):
        freeze_program_scope(p)


def test_historical_timeline_distinguishes_scope_from_condition_changes(panel):
    result = run_program(ResearchProgram(
        **panel, event="close > 门槛", analysis={"timeline": True},
        sweep={"axes": {"门槛": [0, 99]}},
    ))
    rows = result.analysis.timeline
    assert [r.total for r in rows] == [2, 3, 3, 2, 2]
    assert rows[0].codes.baseline == ["000001", "000002"]
    assert rows[1].codes.joined == ["000003"]
    assert rows[3].codes.left == ["000002"]
    assert all(not row.codes.entered and not row.codes.exited for row in rows)
    assert sum(r.events for r in rows) == result.sweep.trials[0].events == 12


def test_market_uses_full_cross_section_and_only_observed_dates(panel):
    p = ResearchProgram(
        **panel, universe="codes", codes=["000001"], event="上涨 > 0",
        market={"上涨": {"field": "advance_pct"}, "成交": {"field": "amount_yi"},
                "指数": {"field": "return_pct", "benchmark": "000300.SH", "window": 2},
                "位置": {"field": "ma_gap_pct", "benchmark": "000300.SH", "window": 2}},
    )
    result = run_program(p)
    assert result.market[0].valid_stocks == 3
    assert result.market[0].values["上涨"] == pytest.approx(100/3)
    assert result.market[0].values["成交"] == 3
    assert result.market[1].values["指数"] is None
    assert result.market[2].values["指数"] == pytest.approx(20)
    assert result.current[0].values["上涨"] == 50
    assert result.current[0].values["位置"] == pytest.approx(100*(12/13.5 - 1))
    path = index_history.DATA_DIR / "index_daily_000300.SH.parquet"
    frame = pd.read_parquet(path)
    frame.drop(3).to_parquet(path)
    assert plan_program(p).sources[-1].missing_dates == [DAYS[3]]
    assert run_program(p).current[0].values["指数"] is None


def test_sweep_shared_inputs_independent_masks_and_purged_validation(panel, monkeypatch):
    calls = []
    read = pd.read_parquet

    def count(*args, **kwargs):
        calls.append(1)
        return read(*args, **kwargs)

    monkeypatch.setattr(pd, "read_parquet", count)
    p = ResearchProgram(
        **panel, universe="codes", codes=["000001"],
        sweep={"axes": {"天数": [1, 2], "最低": [9, 11]}, "validation_start": DAYS[3]},
        event="mean(close, 天数) > 最低",
    )
    preflight = plan_program(p)
    assert preflight.combinations == 4 and preflight.formula_history == 1
    assert len(calls) == 5  # 预检也读取相邻报价，核对复权连续性
    calls.clear()
    rows = []
    result = run_program(p, on_event=rows.append)
    assert len(calls) == 5 and len(rows) == 5
    assert [t.events for t in result.sweep.trials] == [5, 3, 4, 3]
    assert [t.removed_events for t in result.sweep.trials] == [0, 2, 1, 2]
    window = result.sweep.trials[0].windows[0]
    assert (window.train_count, window.crossing, window.validation_count) == (2, 1, 1)
    assert window.train_mean_pct == pytest.approx((10 + 100/11)/2)
    assert window.validation_mean_pct == pytest.approx(100/13)
    assert result.sweep.trials[0].windows[1].validation_mean_pct is None
    effect = result.sweep.sensitivity[0]
    assert effect.pairs == 2 and effect.validation_pairs == 2
    assert effect.validation_mean_abs_change_pp == 0
    assert effect.mean_abs_change_pp > 0
    summary = program_output(result, summary=True)
    assert source_matches(json.dumps(summary).encode())[1] == ["000001"]
    assert "matched_codes" not in program_output(result, counts_only=True)


@pytest.mark.parametrize("axes", [
    {"周期": [1, 0]}, {"周期": [2, 1.5]}, {"周期": [2, 2]}, {"周期": [True]},
    {"周期": list(range(1, 66))}, {"周期": [5], "未用": [0]}, {"close": [1]},
])
def test_every_trial_is_checked_before_data_access(axes):
    with pytest.raises(ValidationError):
        ResearchProgram(sweep={"axes": axes}, paths={"windows": [1]}, event="close > mean(close, 周期)")


def test_incompatible_modes_and_boundaries(panel):
    with pytest.raises(ValidationError):
        ResearchProgram(**panel, event="open > 0", universe="personal")
    with pytest.raises(ValidationError):
        ResearchProgram(**panel, event="open > 0", market={"a": {"field": "return_pct"}})
    with pytest.raises(ValidationError):
        ResearchProgram(**panel, event="open > 0", market={"a": {"field": "advance_pct", "benchmark": "000300.SH"}})
    with pytest.raises(ValueError, match="验证"):
        run_program(ResearchProgram(
            **panel, event="volume > a", sweep={"axes": {"a": [10,20]}, "validation_start": DAYS[0]},
        ))


def test_later_adjustment_cannot_flip_earlier_price_threshold_or_rank(panel):
    query = ResearchProgram(**panel, event="close >= 10", rules={"相对": "scope_percentile(close)"},
                            metrics={"均价": {"field": "ma_close", "window": 2}})
    old = run_program(query)
    for day in DAYS[3:]:
        path = ohlc_history._facts_path(day.strftime("%Y%m%d"))
        df = pd.read_parquet(path)
        stock = df.ts_code.eq("000001.SZ")
        df.loc[stock, "adj_factor"] = 2
        for field in ("close", "low", "open", "high", "pre_close"):
            df[field] = df[field].astype(float)
            df.loc[stock, field] /= 2
        df.to_parquet(path)
    result = run_program(query)
    before = {(r.symbol, r.date): (r.close, r.values) for r in old.events if r.date < DAYS[3]}
    after = {(r.symbol, r.date): (r.close, r.values) for r in result.events if r.date < DAYS[3]}
    assert before == after
    event = next(r for r in result.events if r.date == DAYS[2] and r.symbol == "000001")
    assert event.close == 12 and event.paths[0].high.price == 13
    assert event.paths[0].return_pct == pytest.approx(100/12)
    assert "000001" not in result.scope_codes or not any(r.symbol == "000001" for r in result.current)
    all_days = run_program(ResearchProgram.model_validate({**query.model_dump(), "event": "close > 0"}))
    on_split = next(r for r in all_days.events if r.date == DAYS[3] and r.symbol == "000001")
    assert on_split.close == 6.5 and on_split.values["均价"] == 6.25
