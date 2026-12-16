"""逐股缓存与按交易日原始截面的共用读取、复权、补缺边界。"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from kan.data import ohlc_history as facts
from kan.domain.discovery import DiscoveryQuery
from kan.domain.market_study import StudyCondition
from kan.service import discovery, job_service
from kan.service import trend_search as search


def write_day(day, values):
    rows = []
    for symbol, (price, factor) in values.items():
        rows.append({"ts_code": f"{symbol}.SZ", "trade_date": day.strftime("%Y%m%d"),
                     "open": price, "high": price, "low": price, "close": price,
                     "pre_close": 50. if factor == 2 and price == 50 else np.nan,
                     "vol": 100 if pd.notna(price) else np.nan, "adj_factor": factor})
    pd.DataFrame(rows).to_parquet(facts._facts_path(day.strftime("%Y%m%d")))


def test_batch_evidence_and_discovery_share_adjustment_and_holes(tmp_path, monkeypatch):
    days = pd.bdate_range("2026-10-12", periods=5).date.tolist()
    codes = ["000001", "000002", "000003", "000004"]
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    monkeypatch.setattr(facts, "_query", lambda *a, **k: pytest.fail("只读研究不能下载日线"))
    for day, price, factor in zip(days, [100, 50, 50, 51, 52], [1, 2, 2, 2, 2], strict=True):
        write_day(day, {
            codes[0]: (price, factor),
            codes[1]: (np.nan if day == days[-1] else 50, 1),
            codes[2]: (10, 0 if day == days[-2] else 1),
        })
    # 过期且基准不同的逐股缓存不能用来填错因子日；没有截面的股票可从整份逐股缓存读取。
    legacy = pd.DataFrame({"date": days, "open": 20., "high": 20., "low": 20., "close": 20.,
                           "volume": 1., "_source": "legacy_provider"})
    frames = {codes[0]: legacy.iloc[:-1], codes[2]: legacy.iloc[:-1], codes[3]: legacy}
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda symbol, **kwargs: frames.get(symbol))
    monkeypatch.setattr(search, "resolve_market_calendar", lambda as_of=None, **kwargs: (days, as_of or days[-1]))
    monkeypatch.setattr(discovery, "resolve_market_calendar", search.resolve_market_calendar)
    monkeypatch.setattr(search, "resolve_study_members", lambda scope, symbols: [(s, s) for s in (symbols or codes)])
    monkeypatch.setattr(search, "_industries", lambda: {})
    before = {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()}
    reads = []
    original = pd.read_parquet
    def record(path, **kwargs):
        reads.append(path)
        return original(path, **kwargs)
    monkeypatch.setattr(pd, "read_parquet", record)
    query = search.TrendSearchQuery(universe="all", conditions=[
        StudyCondition(field="return_pct", window=2, operator="gte", value=0),
    ], compare_to="previous_session")
    result = search.search_trends(query)
    assert len(reads) == len(set(reads)) == len(days)
    assert result.coverage.total == 4 and result.coverage.missing == 2
    a, b = result.rows
    assert a.close == 52 and a.price_basis == facts.PRICE_BASIS and a.price_basis_date == days[-1]
    assert b.symbol == codes[3] and b.close == 20 and b.source == "legacy_provider"
    e = search.trend_search_evidence(query, codes[0])
    assert e.row == a and [bar.close for bar in e.bars] == [50, 50, 50, 51, 52]
    prior = search.trend_search_evidence(query, codes[0], days[-2])
    assert prior.row.price_basis_date == days[-1] and prior.bars[-1].date == days[-2]
    ref = query.model_copy(update={"reference": search.StudyReference(symbol=codes[0], as_of=days[2]),
                                  "conditions": [StudyCondition(field="shape_distance", window=2, operator="gte", value=0)]})
    assert [bar.close for bar in search.trend_search_evidence(ref, codes[0]).reference_bars] == [50, 50]
    disc = discovery.discover_market(DiscoveryQuery(as_of=days[-1], window=2))
    assert disc.latest_cached_session == days[-1]
    assert disc.members[0].return_pct == a.values["return_pct.2"]
    assert disc.market.current.available == 2 and not disc.members[1].latest_available
    assert {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()} == before


def test_legacy_history_can_cover_missing_file_without_mixing_bases(tmp_path, monkeypatch):
    days = pd.bdate_range("2026-11-02", periods=5).date.tolist()
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    code = "000001"
    for day in [days[-3], days[-1]]:
        write_day(day, {code: (10., 1.)})
    stock = pd.DataFrame({"date": days, "open": 20., "high": 20., "low": 20., "close": 20.})
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda _, **kwargs: stock)
    stock.loc[[2, 4], ["open", "high", "low", "close"]] = 10.
    stock.attrs.update(price_basis=facts.PRICE_BASIS, price_basis_date=days[-1].isoformat())
    current = search.cached_history_reader([code], days, raw_sessions=days[-3:])(code)
    assert current.close.tolist() == [20., 20., 10., 20., 10.] and current.index[0] == days[0]
    stock.attrs.update(price_basis_date=days[-2].isoformat())
    fixed = search.cached_history_reader([code], days, raw_sessions=days[-3:])(code)
    assert fixed.close.iloc[-1] == 10 and pd.isna(fixed.close.iloc[-2])
    stock.attrs["price_basis_date"] = days[-1].isoformat()
    stock.drop(columns=["date"], inplace=True)
    recovered = search.cached_history_reader([code], days)(code)
    assert recovered.valid.iloc[-1] and recovered.close.iloc[-1] == 10


def test_only_missing_dates_are_fetched_and_failures_do_not_invalidate_existing(tmp_path, monkeypatch):
    days = pd.bdate_range("2026-11-02", periods=4).date.tolist()
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    monkeypatch.setattr("kan.service.market_study.resolve_market_calendar", lambda as_of=None: (days, as_of or days[-1]))
    write_day(days[1], {"000001": (10, 1)})
    existing = facts._facts_path(days[1].strftime("%Y%m%d"))
    fingerprint = existing.read_bytes()
    seen = []
    def fetch(td, *, refresh):
        assert not refresh
        seen.append(td)
        if td == "20261105":
            raise RuntimeError("受限")
        write_day(date.fromisoformat(td), {"000001": (12, 1)})
    monkeypatch.setattr(facts, "_daily_evidence", fetch)
    with pytest.raises(RuntimeError, match="受限"):
        job_service.fetch_missing_sessions(4)
    assert seen == ["20261102", "20261104", "20261105"]
    assert existing.read_bytes() == fingerprint
    seen.clear()
    assert job_service.fetch_missing_sessions(3, days[-2]) == {
        "as_of": days[-2].isoformat(), "sessions": 3, "existing": 3, "fetched": 0}
    assert not seen


def test_sync_uses_exact_history_for_segment_condition_and_fixed_reference(monkeypatch):
    days = pd.bdate_range("2025-01-02", periods=440).date.tolist()
    monkeypatch.setattr(search, "resolve_market_calendar", lambda as_of=None: (days, days[-1]))
    captured = []
    monkeypatch.setattr(facts, "fetch_missing_facts", lambda sessions: captured.extend(sessions) or {})
    c = StudyCondition(field="min_segment_return_pct", window=70, operator="gt", value=0)
    q = search.TrendSearchQuery(as_of=days[-1], compare_to=days[-15], conditions=[c])
    search.sync_trend_history(q)
    assert captured == days[-225:]
    captured.clear()
    ref = search.StudyReference(symbol="000001", as_of=days[5])
    search.sync_trend_history(search.TrendSearchQuery(reference=ref, conditions=[
        StudyCondition(field="shape_distance", window=4, operator="lt", value=2),
    ]))
    assert captured == days[2:6] + days[-5:]
    captured.clear()
    q = search.TrendSearchQuery(compare_to=days[100], conditions=[
        StudyCondition(field="min_segment_return_pct", window=20, operator="gte", value=0),
    ])
    search.sync_trend_history(q)
    assert captured == days[40:101] + days[-61:]
    captured.clear()
    search.sync_trend_history(search.TrendSearchQuery())
    assert captured == days[-180:]


def test_corrupt_daily_facts_identify_the_date_without_overwriting(tmp_path, monkeypatch):
    cutoff = date(2026, 12, 3)
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    path = facts._facts_path("20261203")
    path.write_bytes(b"broken file")
    with pytest.raises(ValueError, match="本地原始日线截面 20261203 无法读取"):
        search.cached_history_reader(["000001"], [cutoff])
    assert path.read_bytes() == b"broken file"


def test_discovery_matrix_and_dataframe_have_identical_facts_and_fingerprints(tmp_path, monkeypatch):
    """有效截面、省略成员、损坏日线与同基准长历史可在一次观察中共存。"""
    days = pd.bdate_range("2026-11-02", periods=6).date.tolist()
    codes = ["000001", "000002", "000003", "000004"]
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    monkeypatch.setattr(discovery, "resolve_market_calendar", lambda _: (days, days[-1]))
    monkeypatch.setattr(search, "resolve_study_members", lambda *_: [(s, s) for s in codes])
    monkeypatch.setattr(search, "_industries", lambda: {codes[0]: "甲", codes[2]: "乙"})
    for i, day in enumerate(days[1:], 1):
        write_day(day, {
            codes[0]: (10 + i, 1),
            codes[1]: (20 + i, 1),
            codes[2]: (30 + i, 1),
            codes[3]: (40 + i, 0 if i == 4 else 1),
        })
    # 收盘看似齐全，但最高价小于收盘，不能进入矩阵快路。
    path = facts._facts_path(days[-2].strftime("%Y%m%d"))
    frame = pd.read_parquet(path)
    frame.loc[frame.ts_code == f"{codes[1]}.SZ", "high"] = 1
    frame.to_parquet(path)
    # 略有尾差、仍符合既有同基准判定，必须保留逐股来源和逐股实际值。
    values = np.arange(30., 36.)
    values[-1] += 1e-12
    stock = pd.DataFrame({
        "date": days, "open": values, "high": values, "low": values, "close": values,
        "_source": "daily_history",
    })
    stock.attrs.update(price_basis=facts.PRICE_BASIS, price_basis_date=days[-1].isoformat())
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda symbol, **_: stock if symbol == codes[2] else None)
    query = DiscoveryQuery(window=2, as_of=days[-1])
    frozen = {codes[0], codes[2]}
    with monkeypatch.context() as scoped:
        def frames_only(symbols, sessions, *, raw_sessions, complete_closes):
            return search.cached_history_reader(symbols, sessions, raw_sessions=raw_sessions)

        scoped.setattr(discovery, "cached_history_reader", frames_only)
        expected = discovery.discover_market(query)
        expected_frozen = discovery.discover_market(query, frozen_members=frozen)

    built = []
    get = facts.CachedDailyHistory.get

    def record(panel, symbol):
        built.append(symbol)
        return get(panel, symbol)

    monkeypatch.setattr(facts.CachedDailyHistory, "get", record)
    result = discovery.discover_market(query)
    assert built == codes[1:]
    assert result.model_dump_json() == expected.model_dump_json()
    assert result.members[2].source == "daily_history"
    assert result.market.current.available == 2
    assert [(gap.date, gap.missing) for gap in result.data_gaps] == [(days[-2], 2)]
    assert discovery.discover_market(query, frozen_members=frozen) == expected_frozen

    # 某一整日截面缺失时，每个成员都必须沿用原有行情来源和缺口判定。
    path.unlink()
    built.clear()
    incomplete = discovery.discover_market(query)
    assert built == codes
    assert incomplete.market.current.available == 1
    assert incomplete.members[2].source == "daily_history"

def test_latest_cached_session_is_a_hint_within_the_requested_window(tmp_path, monkeypatch):
    days = pd.bdate_range("2026-11-02", periods=5).date.tolist()
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    for day in [days[0], days[2], days[4]]:
        write_day(day, {"000001": (12., 1.)})
    assert facts.latest_cached_session(days[:4]) == days[2]
    assert facts.latest_cached_session(days[3:4]) is None
