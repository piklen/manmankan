"""按交易日核对事件，所有外部数据和本机目录均隔离。"""

from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from kan.data import market_events as events
from kan.data import ohlc_history, tushare

DAY = date(2026, 12, 8)
TD = "20261208"
ALL = {"top_list_seen", "hm_detail_seen", "limit_up_touched"}
A, B, C, D, E, F = "600001.SH", "000002.SZ", "920003.BJ", "000004.SZ", "000005.SZ", "000006.SZ"


def _quotes():
    # 第四只只有因子，第五只无成交。另附完全相反的复权高价以发现错用。
    return pd.DataFrame(
        {
            "ts_code": [A, B, C, D, E, F],
            "trade_date": TD,
            "high": [11, 19.99, 32, np.nan, 50, 60],
            "vol": [12, 23, 15, np.nan, 0, 10],
            "adj_factor": [0.5, 2, 1, 1, 1, 1],
            "qfq_high": [5.5, 39.98, 32, np.nan, 50, 60],
        }
    )


@pytest.fixture
def feed(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "DATA_DIR", tmp_path)
    monkeypatch.setattr(ohlc_history, "DATA_DIR", tmp_path)
    _quotes().to_parquet(ohlc_history._facts_path(TD))
    replies = {
        "top_list": {
            "fields": ["ts_code", "trade_date", "reason"],
            "items": [[A, TD, "甲"], [A, TD, "乙"], [C, TD, "甲"], [D, TD, "丙"]],
            "has_more": False,
            "count": 0,
        },
        "hm_detail": {
            "fields": ["trade_date", "ts_code", "hm_name"],
            "items": [[TD, B, "席位甲"], [TD, B, "席位乙"]],
            "has_more": False,
            "count": -1,
        },
        "stk_limit": {
            "fields": ["trade_date", "ts_code", "up_limit"],
            "items": [[TD, A, 11], [TD, B, 20], [TD, C, None]],
            "has_more": True,
        },
    }
    calls = []

    def fetch(*, api_name, params, fields, **_):
        assert params == {"trade_date": TD}
        names = {"trade_date", "ts_code"}
        if api_name == "stk_limit":
            names.add("up_limit")
        assert set(fields.split(",")) == names
        calls.append(api_name)
        value = replies[api_name]
        if value is None:
            return None, SimpleNamespace(msg="source failed token=isolated-secret")
        return value, None

    monkeypatch.setattr(tushare, "_resolve_config", lambda: ("isolated-secret", "test"))
    monkeypatch.setattr(tushare, "_post_tushare_api", fetch)
    monkeypatch.setattr(
        ohlc_history, "fetch_missing_facts", lambda *_: pytest.fail("unexpected daily request")
    )
    return calls, replies


def test_deduplicated_lists_and_raw_high_with_independent_gaps(feed):
    calls, _ = feed
    cold = events.exact_market_events(DAY, ALL)
    assert cold.symbol.tolist() == ["600001", "000002", "920003", "000006"]
    assert cold[list(ALL)].isna().all().all() and not calls
    first = events.exact_market_events(DAY, {"top_list_seen"}, sync=True)
    assert first.columns.tolist() == ["symbol", "top_list_seen"]
    assert first.top_list_seen.tolist() == [1, 0, 1, 0]
    assert calls == ["top_list"]
    partial = events.exact_market_events(DAY, ALL)
    assert partial.top_list_seen.equals(first.top_list_seen)
    assert partial.hm_detail_seen.isna().all()
    full = events.exact_market_events(DAY, ALL, sync=True)
    assert calls == ["top_list", "hm_detail", "stk_limit"]
    assert full.hm_detail_seen.tolist() == [0, 1, 0, 0]
    assert full.limit_up_touched.iloc[:2].tolist() == [1, 0]
    assert full.limit_up_touched.iloc[2:].isna().all()
    for api in calls:
        saved = pd.read_parquet(events._path(api, TD))
        assert set(saved) == (
            {"trade_date", "ts_code", "up_limit"}
            if api == "stk_limit"
            else {"trade_date", "ts_code"}
        )
        assert saved.ts_code.is_unique
    assert events.exact_market_events(DAY, ALL, sync=True).equals(full)
    assert len(calls) == 3
    # 修订原始行情后读取同一份涨停价，不能沿用旧的触及结果。
    raw = _quotes()
    raw.loc[0, "high"] = 10.99
    raw.loc[1, "high"] = np.nan
    raw.to_parquet(ohlc_history._facts_path(TD))
    updated = events.exact_market_events(DAY, ALL)
    assert updated.limit_up_touched.iloc[0] == 0
    assert pd.isna(updated.limit_up_touched.iloc[1])
    assert updated.hm_detail_seen.iloc[1] == 1


@pytest.mark.parametrize(
    "problem", ["empty", "day", "more", "count", "total", "code", "cap", "failure"]
)
def test_uncertain_list_cannot_turn_into_a_negative_and_good_sources_still_save(feed, problem):
    calls, replies = feed
    hm = replies["hm_detail"]
    if problem == "empty":
        hm["items"] = []
    elif problem == "day":
        hm["items"][0][0] = "20261207"
    elif problem == "code":
        hm["items"][0][1] = "unknown"
    elif problem == "more":
        hm["has_more"] = True
    elif problem == "cap":
        hm["items"] *= 1000
    elif problem == "failure":
        replies["hm_detail"] = None
    else:
        hm[problem] = 3
    with pytest.raises(ValueError, match=r"2026-12-08.*hm_detail") as exc:
        events.exact_market_events(DAY, ALL, sync=True)
    assert "isolated-secret" not in str(exc.value)
    assert not events._path("hm_detail", TD).exists()
    result = events.exact_market_events(DAY, ALL)
    assert result.hm_detail_seen.isna().all() and not result.top_list_seen.isna().any()
    assert result.limit_up_touched.iloc[0] == 1
    replies["hm_detail"] = {"fields": ["trade_date", "ts_code"], "items": [[TD, B]]}
    calls.clear()
    recovered = events.exact_market_events(DAY, ALL, sync=True)
    assert calls == ["hm_detail"] and recovered.hm_detail_seen.iloc[1] == 1


def test_limit_price_bad_day_duplicate_and_invalid_values_are_unknown(feed):
    _, replies = feed
    details = replies["stk_limit"]
    details["items"][0][0] = "20261207"
    with pytest.raises(ValueError, match=r"stk_limit.*交易日"):
        events.exact_market_events(DAY, {"limit_up_touched"}, sync=True)
    details["items"] = [[TD, A, 11], [TD, A, 12]]
    with pytest.raises(ValueError, match=r"stk_limit.*重复"):
        events.exact_market_events(DAY, {"limit_up_touched"}, sync=True)
    details["items"] = [[TD, A, 0], [TD, B, 21], [TD, C, "bad"], [TD, F, -1]]
    result = events.exact_market_events(DAY, {"limit_up_touched"}, sync=True)
    assert result.limit_up_touched.isna().tolist() == [True, False, True, True]


def test_bad_or_wrong_day_cache_is_not_used_or_replaced_on_failure(feed):
    calls, replies = feed
    cache = events._path("top_list", TD)
    pd.DataFrame({"trade_date": ["20261207"], "ts_code": [A]}).to_parquet(cache)
    prior = cache.read_bytes()
    assert events.exact_market_events(DAY, {"top_list_seen"}).top_list_seen.isna().all()
    assert not calls
    replies["top_list"]["items"] *= 2500
    with pytest.raises(ValueError, match=r"top_list.*上限"):
        events.exact_market_events(DAY, {"top_list_seen"}, sync=True)
    assert cache.read_bytes() == prior
    cache.write_bytes(b"broken")
    assert events.exact_market_events(DAY, {"top_list_seen"}).top_list_seen.isna().all()


def test_missing_daily_facts_are_only_fetched_explicitly(feed, monkeypatch):
    calls, _ = feed
    path = ohlc_history._facts_path(TD)
    path.unlink()
    assert events.exact_market_events(DAY, ALL) is None and not calls

    def supply(days):
        assert days == [DAY]
        _quotes().to_parquet(path)

    monkeypatch.setattr(ohlc_history, "fetch_missing_facts", supply)
    result = events.exact_market_events(DAY, {"top_list_seen"}, sync=True)
    assert len(result) == 4 and calls == ["top_list"]
    _quotes().assign(trade_date="20261207").to_parquet(path)
    assert events.exact_market_events(DAY, ALL) is None
    with pytest.raises(ValueError, match=r"原始日线.*交易日"):
        events.exact_market_events(DAY, ALL, sync=True)
    assert calls == ["top_list"]
