"""成交额的可信单位仅来自原始日截面。"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from kan.data import ohlc_history as facts
from kan.service.market_study import cached_history_reader


def _write(day: date, price: float, factor: float, amount: float | None = None):
    td = day.strftime("%Y%m%d")
    daily = pd.DataFrame({
        "ts_code": ["000001.SZ", "000002.SZ"], "trade_date": td,
        "open": [price, np.nan], "high": [price, np.nan], "low": [price, np.nan],
        "pre_close": [50. if factor == 2 else price, np.nan], "close": [price, np.nan], "vol": [200, np.nan], "adj_factor": factor,
    })
    if amount is not None:
        daily["amount"] = [amount, np.nan]
    daily.to_parquet(facts._facts_path(td))
    return daily


def test_daily_history_preserves_raw_amount_and_handles_missing_column(tmp_path, monkeypatch):
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    days = pd.bdate_range("2026-11-02", periods=3).date.tolist()
    _write(days[0], 100, 1, 123_456.789)
    old = _write(days[1], 50, 2)
    _write(days[2], 51, 2, 200_000)
    panel = facts.CachedDailyHistory(["000001", "000002"], days)
    assert panel.get("000002") is None
    history = panel.get("000001")
    assert history.close.tolist() == [50., 50., 51.]
    assert history.volume.tolist() == [200., 200., 200.]
    np.testing.assert_allclose(history.amount, [123_456.789, np.nan, 200_000], equal_nan=True)
    adjusted = facts.adjust_history(old, days[1].strftime("%Y%m%d"))
    assert adjusted.close.tolist() == [50.] and adjusted.amount.isna().all()
    # 不能将其他必需列也变成可选。
    old.drop(columns="vol").to_parquet(facts._facts_path("20261103"))
    with pytest.raises(ValueError, match=r"20261103 .*缺少必要字段"):
        facts.CachedDailyHistory(["000001"], days)


def test_longer_stock_history_only_uses_amount_from_exact_daily_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    days = pd.bdate_range("2026-11-02", periods=6).date.tolist()
    stock = pd.DataFrame({
        "date": days, "open": 10., "high": 10., "low": 10., "close": 10.,
        "volume": 500., "amount": 999_999., "_source": "stock_file",
    })
    stock.attrs.update(price_basis=facts.PRICE_BASIS, price_basis_date=days[-1].isoformat())
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda *a, **kw: stock)
    assert cached_history_reader(["000001"], days)("000001").amount.isna().all()
    _write(days[2], 10., 1., 250_000)
    _write(days[4], 10., 1.)
    _write(days[5], 10., 1., 300_000)
    selected = cached_history_reader(["000001"], days, raw_sessions=days[-4:])("000001")
    assert selected.index.tolist() == days and selected.valid.all()
    assert selected.volume.eq(500.).all() and selected["_source"].eq("stock_file").all()
    np.testing.assert_allclose(
        selected.amount, [np.nan, np.nan, 250_000, np.nan, np.nan, 300_000], equal_nan=True,
    )
    assert stock.amount.eq(999_999.).all()
