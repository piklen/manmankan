"""自由流通换手率仅来自同日的原始字段，旧截面可以安全补列。"""

from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from kan.data import metrics, tushare
from kan.infra import circuit_breaker

DAY = date(2026, 1, 9)
TD = "20260109"
FREE = "turnover_rate_f"


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics, "DATA_DIR", tmp_path)
    monkeypatch.setattr(metrics, "default_metrics_chain", lambda: pytest.fail("unexpected network"))
    monkeypatch.setattr(metrics, "_load_latest_available_metrics", lambda *_: pytest.fail("stale fallback"))
    path = metrics._metrics_cache_path(TD)
    pd.DataFrame({
        "symbol": ["000002", "000001"], "trade_date": [TD, TD],
        "turnover_rate": [2.0, 1.0], "total_mv": [200.0, 100.0], "pb": [None, 4.0],
        "extra": [8, 9], "_source": ["old", "old"],
    }).to_parquet(path)
    return path


def test_tushare_requests_distinct_raw_turnover_fields(monkeypatch):
    post = Mock(return_value=({
        "fields": ["ts_code", "trade_date", "turnover_rate", FREE],
        "items": [["000001.SZ", TD, "1.2", "3.4"]],
    }, None))
    monkeypatch.setattr(tushare, "_resolve_config", lambda: ("test", "unused"))
    monkeypatch.setattr(tushare, "_post_tushare_api", post)
    monkeypatch.setattr(circuit_breaker, "get_breaker", lambda: Mock(is_down=lambda _: False))

    raw = metrics.TushareMetricsSource().fetch(TD)
    assert post.call_args.kwargs["api_name"] == "daily_basic"
    assert {"turnover_rate", FREE} <= set(post.call_args.kwargs["fields"].split(","))
    row = metrics._normalize_metrics(raw, source="synthetic").iloc[0]
    assert (row.symbol, row.trade_date, row.turnover_rate, row.turnover_rate_f) == ("000001", DAY, 1.2, 3.4)


@pytest.mark.parametrize("empty_column", [False, True])
def test_sync_enriches_only_missing_values_and_reuses_the_snapshot(cache, monkeypatch, empty_column):
    if empty_column:
        pd.read_parquet(cache).assign(turnover_rate_f=float("nan")).to_parquet(cache)
    old = metrics.exact_market_metrics(DAY, {FREE})
    assert FREE not in old or old[FREE].isna().all()
    raw = pd.DataFrame({
        "symbol": ["000003", "000001"], "trade_date": [TD, TD],
        "turnover_rate": [3.0, 77.0], FREE: ["6.5", "0"], "pb": [2.5, 88.0],
    })
    fetch = Mock(return_value=(raw, "synthetic"))
    monkeypatch.setattr(metrics, "default_metrics_chain", lambda: SimpleNamespace(fetch=fetch))

    wanted = {FREE, "turnover_rate", "total_mv"}
    updated = metrics.exact_market_metrics(DAY, wanted, sync=True).set_index("symbol")
    assert updated.index.tolist() == ["000002", "000001", "000003"]
    assert updated.trade_date.tolist() == [DAY] * 3
    assert updated.turnover_rate.tolist() == [2.0, 1.0, 3.0]
    assert updated.loc["000001", ["total_mv", "pb", "extra", FREE]].tolist() == [100, 4, 9, 0]
    assert updated.loc["000002", ["total_mv", "extra"]].tolist() == [200, 8]
    assert pd.isna(updated.loc["000002", FREE])
    assert updated.loc["000003", FREE] == 6.5
    assert updated["_source"].tolist() == ["old", "old", "synthetic"]

    before = cache.read_bytes()
    for sync in (False, True):
        reloaded = metrics.exact_market_metrics(DAY, wanted, sync=sync).set_index("symbol")
        pd.testing.assert_frame_equal(reloaded, updated)
    fetch.assert_called_once_with(TD)
    assert cache.read_bytes() == before


@pytest.mark.parametrize(("patch", "error"), [
    (None, "截面不可用"), ({}, FREE), ({FREE: -1}, FREE), ({FREE: float("inf")}, FREE),
    ({FREE: None}, FREE), ({FREE: "bad"}, FREE), ({FREE: 9, "trade_date": "20260108"}, "交易日"),
    ({FREE: 9, "symbol": ["000001", " 000001"]}, "重复"),
    ({FREE: 9, "symbol": [None]}, "股票代码"),
])
def test_bad_or_partial_feed_never_replaces_valid_cache(cache, monkeypatch, patch, error):
    before = cache.read_bytes()
    result = None
    if patch is not None:
        raw = pd.DataFrame({"symbol": ["000001"], "trade_date": TD, "turnover_rate": 2.0, **patch})
        result = raw, "synthetic"
    monkeypatch.setattr(metrics, "default_metrics_chain", lambda: SimpleNamespace(fetch=lambda td: result))
    with pytest.raises(ValueError, match=error):
        metrics.exact_market_metrics(DAY, {FREE}, sync=True)
    assert cache.read_bytes() == before
    assert metrics.exact_market_metrics(date(2026, 1, 12), {FREE}) is None
