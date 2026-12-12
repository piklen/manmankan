"""合成样本核对附加输入的公告时点、周期边界、分钟完整性以及缺数传播。"""
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from kan.data import fundamentals, metrics, minute_history, moneyflow, ohlc_history
from kan.data.research_inputs import input_history, input_plan, load_inputs
from kan.domain.programs import ResearchProgram
from kan.domain.research_inputs import MinuteInput
from kan.service import market_study, trend_search

SYMBOL = "000001"
DAYS = pd.bdate_range("2026-03-30", periods=20).date.tolist()


def program(inputs, event="close > 0", **kwargs):
    return ResearchProgram.model_validate({
        "universe": "codes", "codes": [SYMBOL], "event": event, "inputs": inputs,
        "lookback_days": 2, "sample_policy": "every", **kwargs,
    })


def prices(days):
    values = np.arange(1.0, len(days) + 1)[None, :]
    return {key: values.copy() for key in ("open", "high", "low", "close", "volume")}


def disclosure(ann_date, value, end_date="2025-12-31"):
    return {"symbol": SYMBOL, "ann_date": ann_date, "end_date": end_date, "value": value}


def bar(day, time, close=10.0):
    return {"symbol": SYMBOL, "date": day, "time": time, "open": 10, "high": 12, "low": 8, "close": close, "volume": 100, "amount": 1010}


def test_reports_use_strictly_past_announcements_no_forward_or_revision_leak():
    rows = [
        disclosure(DAYS[0], 4), disclosure(DAYS[1], 5), disclosure(DAYS[2], 9, "2025-09-30"),
        disclosure(DAYS[3], 6, "2026-03-31"), disclosure(DAYS[3], 7, "2026-03-31"),
        disclosure(DAYS[4], 8, "2026-03-31"), disclosure(DAYS[-1], 10, "2026-03-31"),
    ]
    query = program({"回报率": {"kind": "finance", "field": "roe", "rows": rows}})
    days = DAYS[:6]
    values, notes = load_inputs(query, [SYMBOL], days, days, prices(days), sync=True)
    np.testing.assert_allclose(values["回报率"][0], [np.nan, 4, 5, 5, np.nan, 8], equal_nan=True)
    assert "修订" in notes[-1]
    sources, _ = input_plan(query, days, days)
    assert sources[0].missing_dates == [days[0], days[4]]
    with pytest.raises(ValidationError):
        program({"错误": {"kind": "finance", "field": "roe", "rows": [disclosure("2025-01-01", 1)]}})


def test_period_prices_never_read_current_week_or_month_and_do_not_ignore_gaps():
    days = pd.bdate_range("2025-12-15", "2026-02-04").date.tolist()
    p = prices(days)
    q = program({
        "前月": {"kind": "period", "period": "month", "field": "return_pct"},
        "两周均价": {"kind": "period", "period": "week", "field": "ma_close", "window": 2},
        "周高": {"kind": "period", "period": "week", "field": "high"},
    })
    assert input_history(q) == 46
    january = days.index(date(2026, 1, 30))
    december = days.index(date(2025, 12, 31))
    result, _ = load_inputs(q, [SYMBOL], days, days, p, sync=False)
    assert np.isnan(result["前月"][0, january])
    assert result["前月"][0, -1] == pytest.approx(((january + 1) / (december + 1) - 1) * 100)
    assert result["周高"][0, -1] == january + 1
    assert result["两周均价"][0, -1] == (january + 1 + january - 4) / 2
    p["close"][0, january - 1] = np.nan
    missing, _ = load_inputs(q, [SYMBOL], days, days, p, sync=False)
    assert all(np.isnan(series[0, -1]) for series in missing.values())


def test_minute_bars_exclude_lunch_and_future_bars_require_complete_boundaries():
    days = DAYS[-2:]
    rows = [
        bar(days[0], "11:30"), bar(days[0], "13:05", 11), bar(days[0], "13:10", 9),
        bar(days[1], "13:05", 10),
    ]
    config = {"kind": "minute", "start": "11:25", "end": "13:05", "rows": rows}
    q = program({"m_"+f: {**config, "field": f} for f in ["return_pct", "vwap", "amplitude_pct", "volume"]})
    values, _ = load_inputs(q, [SYMBOL], days, days, prices(days), sync=True)
    for key, expected in (("return_pct", 10), ("vwap", 10.1), ("amplitude_pct", 40), ("volume", 200)):
        assert values["m_"+key][0, 0] == pytest.approx(expected)
        assert np.isnan(values["m_"+key][0, 1])
    for patch in ({"freq": 15}, {"end": "12:00"}, {"rows": [rows[0], rows[0]]}, {"provider": "baostock"}):
        with pytest.raises(ValidationError):
            MinuteInput.model_validate({**config, "field": "open", **patch})


def test_minute_cache_shared_per_symbol_and_preflight_does_not_fetch(tmp_path, monkeypatch):
    calls = []

    def fetch(code, source, freq, days):
        calls.append((code, source, freq, days))
        return pd.DataFrame([dict(bar(d, "09:35"), minute=575) for d in days])

    monkeypatch.setattr(minute_history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(minute_history, "_fetch", fetch)
    req = {"kind": "minute", "start": "09:30", "end": "09:35"}
    q = program({"高": {**req, "field": "high"}, "低": {**req, "field": "low"}})
    missing, _ = input_plan(q, DAYS, DAYS, history=0)
    assert not calls and all(s.missing_dates == DAYS[-2:] for s in missing)
    data, _ = load_inputs(q, [SYMBOL], DAYS, DAYS, prices(DAYS), sync=True, history=0)
    assert calls == [(SYMBOL, "baostock", 5, DAYS[-2:])]
    assert data["高"][0, -1] == 12 and data["低"][0, -1] == 8
    assert np.isnan(data["高"][0, -3])
    ready, _ = input_plan(q, DAYS, DAYS, history=0)
    assert not any(s.missing_dates for s in ready)
    load_inputs(q, [SYMBOL], DAYS, DAYS, prices(DAYS), sync=True, history=0)
    assert len(calls) == 1


def test_real_engine_combines_announcements_valuation_flow_period_intraday_with_daily(tmp_path, monkeypatch):
    from kan.service.programs import run_program

    for module in (metrics, fundamentals, moneyflow):
        monkeypatch.setattr(module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda *_a, **_kw: (DAYS, DAYS[-1]))
    monkeypatch.setattr(trend_search, "resolve_study_members", lambda *_: [(SYMBOL, "甲")])
    monkeypatch.setattr(trend_search, "_industries", lambda: {})

    monkeypatch.setattr(ohlc_history, "DATA_DIR", tmp_path)
    for value, d in enumerate(DAYS, 1):
        td = d.strftime("%Y%m%d")
        pd.DataFrame([{
            "ts_code": SYMBOL + ".SZ", "trade_date": td, "open": value, "close": value,
            "high": value, "low": value, "vol": 100, "adj_factor": 1,
        }]).to_parquet(ohlc_history._facts_path(td))
    for d in DAYS[-2:]:
        td = d.strftime("%Y%m%d")
        pd.DataFrame([{"symbol": SYMBOL, "trade_date": d, "pe_ttm": 12}]).to_parquet(metrics._metrics_cache_path(td))
        # 前一个交易日只存在错误日期的资金记录，不得替代其当天的数据。
        pd.DataFrame([{"symbol": SYMBOL, "trade_date": DAYS[-1], "net_amount": 100}]).to_parquet(moneyflow._cache_path(td))
    pd.DataFrame([disclosure(DAYS[-3], 9)]).rename(columns={"value": "roe"}).to_parquet(fundamentals._cache_path(SYMBOL))
    q = program({
        "前周": {"kind": "period", "period": "week", "field": "return_pct"},
        "早盘": {"kind": "minute", "field": "high", "start": "09:30", "end": "09:35",
               "rows": [bar(d, "09:35") for d in DAYS[-2:]]},
        "资金": {"kind": "moneyflow", "field": "net_amount"},
        "估值": {"kind": "valuation", "field": "pe_ttm"},
        "回报率": {"kind": "finance", "field": "roe"},
    }, "前周 > 0 and 回报率 > 0 and 估值 > 0 and 资金 > 0 and 早盘 > 0 and close > 0")
    plans, _ = input_plan(q, DAYS, DAYS, history=0)
    assert next(s for s in plans if s.source == "moneyflow").missing_dates == [DAYS[-2]]
    result = run_program(q)
    assert result.coverage.historical_evaluated == result.coverage.events == 1
    assert result.current[0].values["回报率"] == 9
    assert result.current[0].values["资金"] == 100
    assert result.current[0].values["早盘"] == 12



def test_explicit_sync_repairs_missing_bar_and_amount_without_overwriting_prices(tmp_path, monkeypatch):
    monkeypatch.setattr(minute_history, "DATA_DIR", tmp_path)
    d = DAYS[-1]
    table = pd.DataFrame([{**bar(d, "09:35"), "minute": 575, "amount": np.nan}])
    table.to_parquet(tmp_path / f"minutes_baostock_5_{SYMBOL}.parquet")
    query = program({"均价": {"kind": "minute", "field": "vwap", "start": "09:30", "end": "09:40"},
                     "早高": {"kind": "minute", "field": "high", "start": "09:30", "end": "09:35"}})
    assert input_plan(query, [d], [d])[0][0].missing_dates == [d]
    newer = pd.DataFrame([{**bar(d, "09:35"), "minute": 575, "high": 15},
                          {**bar(d, "09:40"), "minute": 580}])
    monkeypatch.setattr(minute_history, "_fetch", lambda *_: newer)
    result, _ = load_inputs(query, [SYMBOL], [d], [d], prices([d]), sync=True)
    assert result["早高"][0, 0] == 12
    assert result["均价"][0, 0] == pytest.approx(10.1)
    assert not any(s.missing_dates for s in input_plan(query, [d], [d])[0])


def test_sync_permission_failure_and_partial_company_refresh(tmp_path, monkeypatch):
    from kan.data import research_inputs
    from kan.data.tushare import TushareApiError

    days = DAYS[-2:]
    for module in (fundamentals, moneyflow, minute_history):
        monkeypatch.setattr(module, "DATA_DIR", tmp_path)
    for module in (research_inputs, minute_history):
        monkeypatch.setattr(module, "_resolve_config", lambda: ("test", ""))
        monkeypatch.setattr(module, "_post_tushare_api", lambda **kw: (None, TushareApiError(40203, "", kw["api_name"])))
    for config in ({"kind": "minute", "field": "high", "freq": 1, "start": "09:30", "end": "09:31"},
                   {"kind": "moneyflow", "field": "net_amount"}):
        with pytest.raises(ValueError, match="40203"):
            load_inputs(program({"样本": config}), [SYMBOL], days, days, prices(days), sync=True)
    codes = [SYMBOL, "000002"]
    for code in codes:
        pd.DataFrame([{"end_date": DAYS[0], "ann_date": DAYS[1], "roe": 10}]).to_parquet(fundamentals._cache_path(code))
    monkeypatch.setattr(fundamentals, "fetch_fundamentals", lambda codes: {codes[0]: True})
    req = program({"财务": {"kind": "finance", "field": "roe"}}, codes=codes)
    v, notes = load_inputs(req, codes, days, days, {"close": np.ones((2, 2))}, sync=True)
    assert (v["财务"][0] == 10).all() and np.isnan(v["财务"][1]).all()
    assert any("2 个" in note for note in notes)
