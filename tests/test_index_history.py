"""指数基准只接受同指数、同日的真实收盘；同步测试均使用隔离数据源。"""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from kan.data import index_history as history
from kan.data import tushare

CODE = "000300.SH"
DAYS = [date(2026, 12, i) for i in (4, 7, 8)]


@pytest.fixture
def feed(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "DATA_DIR", tmp_path)
    calls = []
    data = {
        "fields": ["trade_date", "ts_code", "close", "other"],
        "items": [["20261208", CODE, 4100, "unused"], ["20261204", CODE, "4000.5", "unused"]],
        "has_more": False,
        "count": 0,
    }

    def post(*, api_name, params, fields, allow_transport_retries, **_):
        assert api_name == "index_daily" and fields == "ts_code,trade_date,close"
        assert not allow_transport_retries
        calls.append(params)
        return data, None

    monkeypatch.setattr(tushare, "_resolve_config", lambda: ("isolated-secret", "test"))
    monkeypatch.setattr(tushare, "_post_tushare_api", post)
    return calls, data


def test_exact_reindex_and_incremental_sync(feed, tmp_path, monkeypatch):
    calls, data = feed
    with monkeypatch.context() as offline:
        offline.setattr(tushare, "_resolve_config", lambda: pytest.fail("本地读取不得访问配置"))
        assert np.isnan(history.index_closes(CODE, DAYS)).all()
        assert history.index_closes(CODE, [], sync=True).shape == (0,)
    assert not list(tmp_path.iterdir())
    actual = history.index_closes(CODE, DAYS, sync=True)
    np.testing.assert_allclose(actual, [4000.5, np.nan, 4100], equal_nan=True)
    assert calls == [{"ts_code": CODE, "start_date": "20261204", "end_date": "20261208"}]
    cache, = tmp_path.glob("*.parquet")
    assert set(pd.read_parquet(cache)) == {"trade_date", "ts_code", "close"}
    assert np.isnan(history.index_closes("000001.SH", DAYS)).all()
    subset = history.index_closes(CODE, [DAYS[2], DAYS[0], DAYS[2], DAYS[1]])
    np.testing.assert_allclose(subset, [4100, 4000.5, 4100, np.nan], equal_nan=True)
    assert len(calls) == 1
    data["items"] = [["20261207", CODE, 4050, "unused"]]
    np.testing.assert_allclose(history.index_closes(CODE, DAYS, sync=True), [4000.5, 4050, 4100])
    assert calls[-1] == {"ts_code": CODE, "start_date": "20261207", "end_date": "20261207"}
    monkeypatch.setattr(tushare, "_resolve_config", lambda: pytest.fail("完整数据不再联网"))
    np.testing.assert_allclose(history.index_closes(CODE, DAYS, sync=True), [4000.5, 4050, 4100])


@pytest.mark.parametrize("problem", [
    "empty", "wrong_date", "duplicate", "wrong_code", "bad_date", "missing_column",
    "zero", "nan", "truncated", "count",
])
def test_failed_sync_never_overwrites_existing_cache(feed, tmp_path, problem):
    _, data = feed
    history.index_closes(CODE, DAYS, sync=True)
    cache, = tmp_path.glob("*.parquet")
    before = cache.read_bytes()
    row = ["20261207", CODE, 4050, "unused"]
    data["items"] = [row]
    if problem == "empty":
        data["items"] = []
    elif problem == "wrong_date":
        row[0] = "20261208"
    elif problem == "duplicate":
        data["items"].append(row.copy())
    elif problem == "wrong_code":
        row[1] = "399006.SZ"
    elif problem == "bad_date":
        row[0] = "20261299"
    elif problem == "missing_column":
        data["fields"][2] = "open"
    elif problem == "zero":
        row[2] = 0
    elif problem == "nan":
        row[2] = np.nan
    elif problem == "truncated":
        data["has_more"] = True
    else:
        data["count"] = 2
    with pytest.raises(ValueError, match=r"index_daily 000300\.SH 20261207.*同步失败"):
        history.index_closes(CODE, DAYS, sync=True)
    assert cache.read_bytes() == before


def test_explicit_gateway_errors_keep_context_without_secret(feed, monkeypatch):
    with pytest.raises(ValueError, match="指数代码"):
        history.index_closes("../bad.SH", DAYS, sync=True)
    failure = tushare.TushareApiError(403, "permission denied: isolated-secret", "index_daily")
    monkeypatch.setattr(tushare, "_post_tushare_api", lambda **_: (None, failure))
    with pytest.raises(ValueError, match=r"index_daily .*permission denied") as exc:
        history.index_closes(CODE, DAYS, sync=True)
    assert "isolated-secret" not in str(exc.value)

    def timeout(**kwargs):
        raise TimeoutError(kwargs["token"])

    monkeypatch.setattr(tushare, "_post_tushare_api", timeout)
    with pytest.raises(ValueError, match=r"index_daily .*TimeoutError") as exc:
        history.index_closes(CODE, DAYS, sync=True)
    assert "isolated-secret" not in str(exc.value)
    monkeypatch.setattr(tushare, "_resolve_config", lambda: (None, "test"))
    with pytest.raises(ValueError, match="配置"):
        history.index_closes(CODE, DAYS, sync=True)


def test_corrupted_or_wrong_cache_does_not_supply_benchmark(feed, tmp_path):
    calls, _ = feed
    history.index_closes(CODE, DAYS, sync=True)
    cache, = tmp_path.glob("*.parquet")
    rows = pd.read_parquet(cache)
    rows["ts_code"] = "000001.SH"
    rows.to_parquet(cache)
    with pytest.raises(ValueError, match="缓存无效"):
        history.index_closes(CODE, DAYS)
    cache.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="缓存无效"):
        history.index_closes(CODE, DAYS)
    assert len(calls) == 1
    np.testing.assert_allclose(
        history.index_closes(CODE, DAYS, sync=True), [4000.5, np.nan, 4100], equal_nan=True,
    )


def test_etf_caches_raw_close_and_factor_separately_and_only_fills_missing_days(feed, monkeypatch):
    calls = []

    def post(*, api_name, fields, params, **kwargs):
        calls.append((api_name, params["start_date"], params["end_date"]))
        code = params["ts_code"]
        if api_name == "fund_daily":
            data = [["20261204", 10], ["20261207", 5], ["20261208", 6]]
        else:
            assert api_name == "fund_adj" and fields.endswith("adj_factor")
            data = [["20261207", 2], ["20261204", 1]] if len(calls) == 2 else [["20261208", 2]]
        return {"fields": fields.split(","), "items": [[code, day, value] for day, value in data]}, None

    monkeypatch.setattr(tushare, "_post_tushare_api", post)
    etf = f"ETF:{CODE}"
    assert np.isnan(history.benchmark_closes(etf, DAYS)).all() and not calls
    np.testing.assert_allclose(history.benchmark_closes(etf, DAYS, sync=True), [10, 10, np.nan])
    assert np.isnan(history.benchmark_closes(CODE, DAYS)).all()
    np.testing.assert_allclose(history.benchmark_closes(etf, DAYS, sync=True), [10, 10, 12])
    assert calls == [("fund_daily", "20261204", "20261208"), ("fund_adj", "20261204", "20261208"),
                     ("fund_adj", "20261208", "20261208")]
    with pytest.raises(ValueError, match="ETF"):
        history.benchmark_series("ETF:../bad.SH", DAYS, sync=True)
