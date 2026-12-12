"""本机搜索和默认自选组，走实际存储与会话校验。"""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from kan.app import app
from kan.core.models import Stock
from kan.data import industry_map, universe
from kan.storage import paths, positions, watchlist, workspace_db
from kan.web.app import create_app
from kan.web.security import SESSION_HEADER_NAME


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "BASE_DIR", tmp_path)
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path)
    monkeypatch.setattr(paths, "WATCHLIST_PATH", tmp_path / "watchlist.json")
    monkeypatch.setattr(paths, "STOCK_NAMES_CACHE", tmp_path / "stock_names.json")
    monkeypatch.setattr(paths, "POSITIONS_PATH", tmp_path / "positions.json")
    monkeypatch.setattr(positions, "POSITIONS_PATH", paths.POSITIONS_PATH)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    monkeypatch.setattr(universe, "DATA_DIR", tmp_path)
    monkeypatch.setattr(industry_map, "DATA_DIR", tmp_path)

    def no_network(*args, **kwargs):
        pytest.fail("local stock lookup must not fetch")

    monkeypatch.setattr(industry_map, "_fetch_tushare_sw_l1_members", no_network)
    monkeypatch.setattr(universe, "_fetch_tushare_stock_basic_all", no_network)
    monkeypatch.setattr("kan.storage.watchlist_names._load_stock_names", no_network)
    return TestClient(
        create_app(session_token="local-test", recover_jobs=False),
        base_url="http://127.0.0.1",
        headers={SESSION_HEADER_NAME: "local-test", "X-Kan-Web": "1"},
    )


def test_search_matches_local_names_and_listed_market_only(client, tmp_path):
    url = "/api/v1/stocks/search"
    assert client.get(url, params={"q": "600519"}).json() == []
    names = {f"0000{i:02d}": f"银行{i}" for i in range(20)}
    names.update({"000001": "平安银行", "600519": "银行", "600000": "ST 样本"})
    paths.STOCK_NAMES_CACHE.write_text(json.dumps(names))
    (tmp_path / "all_stocks.json").write_text(
        json.dumps([["920002", "北交样本"], ["600519", "其他"]])
    )
    (tmp_path / "sw_l1_map.json").write_text(json.dumps({"600519": "金融"}))
    rows = client.get(url, params={"q": "银行"}).json()
    assert len(rows) == 12
    assert rows[0] == {"symbol": "600519", "name": "银行", "industry": "金融"}
    assert rows[1]["symbol"] == "000000" and rows[1]["industry"] is None
    assert client.get(url, params={"q": "st样本"}).json()[0]["symbol"] == "600000"
    assert client.get(url, params={"q": "920"}).json()[0]["name"] == "北交样本"
    assert client.get(url, params={"q": "600519"}).json() == [rows[0]]
    assert client.get(url, params={"q": " "}).json() == []
    assert client.get(url, params={"q": "x" * 81}).status_code == 422


def test_web_and_cli_share_only_the_default_watchlist(client, tmp_path):
    url = "/api/v1/watchlist"
    runner = CliRunner()
    assert runner.invoke(app, ["add", "000001"]).exit_code == 0
    paths.STOCK_NAMES_CACHE.write_text(json.dumps({"000001": "已有", "600519": "新增"}))
    (tmp_path / "sw_l1_map.json").write_text(json.dumps({"600519": "行业一"}))
    watchlist.create_group("其他")
    original = Stock(symbol="600519", name="另组名称", added_at=date(2025, 12, 1))
    watchlist.add_many([original], group="其他")
    candidate = workspace_db.upsert_candidate(
        list_id="default",
        symbol="600519",
        name="笔记",
        note="保留笔记",
    )
    before = client.get(url).json()
    assert len(before) == 1 and before[0]["name"] == "已有"
    added = client.post(url, json={"symbol": "600519"}).json()
    assert added == [
        *before,
        {
            "symbol": "600519",
            "name": "新增",
            "industry": "行业一",
            "added_at": str(date.today()),
        },
    ]
    assert client.post(url, json={"symbol": "600519"}).json() == added
    assert "600519" in runner.invoke(app, ["list"]).output
    focused = client.get("/api/v1/focus").json()["rows"][1]
    assert focused["sources"] == ["watchlist", "candidate"]
    assert client.delete(f"{url}/600519").json() == before
    assert client.delete(f"{url}/600519").json() == before
    assert watchlist.list_all("其他") == [original]
    assert workspace_db.list_candidate_lists()[0].candidates == [candidate]
    assert runner.invoke(app, ["remove", "000001"]).exit_code == 0
    assert client.get(url).json() == []


def test_watchlist_validates_writes(client):
    url = "/api/v1/watchlist"
    for symbol in ("abcdef", "00001", "１２３４５６", "999999"):
        assert client.post(url, json={"symbol": symbol}).status_code == 422
    assert client.delete(f"{url}/abc").status_code == 422
    assert client.post(url, json={"symbol": "600519", "name": "x"}).status_code == 422
    rejected = client.post(url, json={"symbol": "600519"}, headers={"Origin": "https://other.test"})
    assert rejected.status_code == 403
    assert not paths.WATCHLIST_PATH.exists()


@pytest.mark.parametrize(
    "payload",
    [
        "{bad-data",
        '{"groups":[]}',
        '{"groups":{"A":"invalid"}}',
        '{"groups":{"A":{"stocks":[{}]}}}',
    ],
)
def test_watchlist_invalid_data_is_not_adopted_or_overwritten(client, payload):
    url = "/api/v1/watchlist"
    paths.WATCHLIST_PATH.write_text(payload)
    conflict = client.post(url, json={"symbol": "600519"})
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "watchlist_corrupt"
    assert paths.WATCHLIST_PATH.read_text() == payload
    assert workspace_db.get_state("watchlist") is None


def test_market_and_industry_queries_do_not_fetch_on_cold_or_stale_cache(
    client, tmp_path, monkeypatch
):
    import os

    from kan.service import market_study, trend_search

    monkeypatch.setattr(
        "kan.service.discovery.resolve_market_calendar",
        lambda *_: pytest.fail("fresh workspace needs a list first"),
    )
    empty = client.post("/api/v1/discovery", json={"universe": "all"})
    assert empty.status_code == 422 and "完整上市股票名单" in empty.text
    assert trend_search._industries() == {}
    (tmp_path / "all_stocks.json").write_text(json.dumps([["600519", "甲"], ["920002", "乙"]]))
    (tmp_path / "sw_l1_map.json").write_text(json.dumps({"600519": "银行"}))
    for filename in ("all_stocks.json", "sw_l1_map.json"):
        os.utime(tmp_path / filename, (0, 0))
    with pytest.raises(ValueError, match="完整上市股票名单"):
        market_study.resolve_study_members("all", [])
    monkeypatch.setattr(universe, "_MIN_COMPLETE_STOCKS", 2)
    query = trend_search.TrendSearchQuery(universe="all", industries=["银行"])
    members, industries, _ = trend_search._scope(query)
    assert members == [("600519", "甲")] and industries == {"600519": "银行"}
    assert market_study.resolve_study_members("codes", ["920002"]) == [("920002", "乙")]


def test_explicit_market_updates_refresh_directory_without_breaking_offline(client, monkeypatch):
    from kan.data import tushare
    from kan.domain.job import MarketRefreshRequest
    from kan.service import job_service, market_study, trend_search

    day = date(2026, 1, 5)
    calls = []
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda _: ([day], day))
    monkeypatch.setattr(
        trend_search, "resolve_market_calendar", market_study.resolve_market_calendar
    )
    monkeypatch.setattr(
        "kan.data.ohlc_history.fetch_missing_facts", lambda *_a, **_kw: {"existing": 1}
    )
    monkeypatch.setattr(tushare, "_resolve_config", lambda: (None, ""))
    assert job_service.fetch_missing_sessions(1) == {"existing": 1}

    monkeypatch.setattr(tushare, "_resolve_config", lambda: ("test", "stub"))
    monkeypatch.setattr(
        universe,
        "fetch_all_stocks",
        lambda force=False: calls.append(("list", force)) or [("600519", "甲")],
    )
    monkeypatch.setattr(
        industry_map,
        "fetch_sw_l1_map",
        lambda force=False: calls.append(("industry", force)) or {"600519": "银行"},
    )
    job_service.fetch_missing_sessions(1)
    assert calls == [("list", False), ("industry", False)]
    calls.clear()
    query = trend_search.TrendSearchQuery(universe="codes", codes=["600519"])
    trend_search.sync_trend_history(query)
    assert not calls
    trend_search.sync_trend_history(trend_search.TrendSearchQuery(universe="all"))
    assert calls == [("list", False), ("industry", False)]
    calls.clear()
    assert job_service._resolve_refresh_targets(MarketRefreshRequest(scope="all", force=True)) == [
        "600519"
    ]
    assert calls == [("list", True), ("industry", True)]
