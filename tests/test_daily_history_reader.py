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
    monkeypatch.setattr(search, "resolve_market_calendar", lambda as_of=None: (days, as_of or days[-1]))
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
