"""用合成行情检验跨批次复权、盘后可见性和稀疏事件。"""

import numpy as np
import pandas as pd
import pytest

from kan.data import chip, sentiment, tushare
from kan.data import ohlc_history as bars
from kan.domain.programs import ResearchProgram
from kan.domain.research import ResearchDimension
from kan.service import market_study
from kan.service.programs import plan_program, run_program
from kan.service.research_service import _metric_evidence

DAYS = pd.bdate_range("2025-03-03", periods=5).date.tolist()
DATES = [d.strftime("%Y%m%d") for d in DAYS]
CODE = "000001.SZ"


def quote(j, price, reference, factor):
    return {"ts_code": CODE, "trade_date": DATES[j], "open": price, "high": price, "low": price, "close": price,
            "pre_close": reference, "pct_chg": (price / reference - 1) * 100,
            "vol": 10, "amount": 100, "adj_factor": factor}


@pytest.fixture
def market(tmp_path, monkeypatch):
    monkeypatch.setattr(bars, "DATA_DIR", tmp_path)
    monkeypatch.setattr(chip, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sentiment, "DATA_DIR", tmp_path)
    monkeypatch.setattr(market_study, "resolve_market_calendar", lambda d, **_: (DAYS, d or DAYS[-1]))
    rows = [quote(0, 10, 9, 1), quote(1, 12, 10, 1), quote(2, 6, 6, 2),
            quote(3, 3, 6, 2), quote(4, 4, 3, 2)]
    for row in rows:
        pd.DataFrame([row]).to_parquet(bars._facts_path(row["trade_date"]))
    return rows


def program(**opts):
    return ResearchProgram(universe="codes", codes=["000001"], as_of=DAYS[-1], lookback_days=4,
                           sample_policy="every", paths={"windows": [1, 2]}, **opts)


def test_mixed_batches_preserve_proof_recheck_and_roll(market, monkeypatch):
    # 分拆后真实跌幅为 50%，断点由不到 25% 的因子错误造成。
    old = bars._facts_path(DATES[2])
    pd.DataFrame([{**market[2], "adj_factor": 2.25}]).to_parquet(old)
    proof = old.read_bytes()
    p = program(event="close > 0", metrics={"move": {"field": "change_pct"}})
    calls = []

    def query(api, params, fields):
        calls.append((api, params))
        return pd.DataFrame(market).assign(vol=999)[fields.split(",")]

    monkeypatch.setattr(bars, "_query", query)
    assert plan_program(p).sources[-1].missing_dates == DAYS[1:4]
    with pytest.raises(ValueError, match="复权连续性"):
        run_program(p)
    assert not calls
    first = run_program(p, sync=True)
    assert len(calls) == 2 and all(params["ts_code"] == CODE for _, params in calls)
    assert first == run_program(p, sync=True) and len(calls) == 2
    assert old.read_bytes() == proof
    assert pd.read_parquet(bars._facts_path(DATES[2])).vol.iloc[0] == 10
    assert [e.close for e in first.events] == [4, 3, 6, 6]
    assert first.events[1].values["move"] == -50
    path = first.events[-1].paths[1]
    assert path.return_pct == path.max_drawdown_pct == -50
    assert bars.CachedDailyHistory(["000001"], DAYS[2:]).get("000001").close.tolist() == [6, 3, 4]
    trusted = bars._facts_path(DATES[2]).read_bytes()
    # 局部刷新仍有断点，或复查漏掉已有报价，均不能替换可信缓存。
    def bad_day(api, td, fields):
        row = market[DATES.index(td)]
        return pd.DataFrame([{**row, "adj_factor": 1.5 if td == DATES[2] else row["adj_factor"]}])[fields.split(",")]

    monkeypatch.setattr(bars, "_daily_frame", bad_day)
    with pytest.raises(ValueError, match="复权连续性"):
        bars.load_adjusted_history(DATES[1:4], refresh=True)
    assert bars._facts_path(DATES[2]).read_bytes() == trusted
    market.pop(2)

    def partial(api, td, fields):
        return pd.DataFrame([r for r in market if r["trade_date"] == td], columns=fields.split(","))

    monkeypatch.setattr(bars, "_daily_frame", partial)
    with pytest.raises(ValueError, match="丢失原有"):
        bars.load_adjusted_history(DATES, refresh=True)
    assert bars._facts_path(DATES[2]).read_bytes() == trusted


def test_resumption_precision_new_listing_and_independent_percent(market):
    resume = pd.DataFrame([quote(3, 6, 6, 2.0001), {**quote(3, 20, 2, 4), "ts_code": "000002.SZ"}])
    check = bars.Continuity()
    check.observe(DATES[3], resume.drop(columns="pre_close"))
    check.observe(DATES[2], pd.DataFrame([{**market[2], "close": np.nan}]))
    check.observe(DATES[1], pd.DataFrame([market[1]]))
    check.require_valid()
    check = bars.Continuity()
    check.observe(DATES[3], pd.DataFrame([quote(3, 6, 6, 2.0019)]))
    check.observe(DATES[1], pd.DataFrame([market[1]]))
    assert check.minor == 1 and not check.breaks


def test_chip_next_session_split_zero_missing_and_detail(market, monkeypatch):
    def row(j, cost, winner):
        return {"symbol": "000001", "trade_date": DAYS[j], "cost_50pct": cost, "winner_rate": winner}

    for j, cost, winner in [(0, 9, 10), (1, 10, 0), (3, 3, 70), (4, 99, 90)]:
        pd.DataFrame([row(j, cost, winner)]).to_parquet(chip._cache_path(DATES[j]))
    detail = pd.DataFrame({"ts_code": CODE, "trade_date": DATES[1], "price": [10., 11.], "percent": [85., 84.]})
    detail.to_parquet(chip.DATA_DIR / f"cyq_chips_{CODE}_{DATES[1]}.parquet")
    monkeypatch.setattr(tushare, "_resolve_config", lambda: pytest.fail("只读时不能访问凭证"))
    p = program(event="mid > 0", inputs={
        "mid": {"kind": "chip", "field": "cost_50pct"},
        "rate": {"kind": "chip", "field": "winner_rate"},
        "delta": {"kind": "chip", "field": "winner_rate", "change": True},
        "verified": {"kind": "chip", "field": "cost_50pct", "verify_distribution": True},
    })
    assert plan_program(p).sources[-1].last_date == DAYS[3]
    result = run_program(p)
    assert [r.date for r in result.events] == [DAYS[4], DAYS[2], DAYS[1]]
    assert result.events[1].values == {"mid": 5, "rate": 0, "delta": -10, "verified": None}
    assert result.events[0].values["delta"] is None
    assert "169.0000%" in result.chip_observations[1].detail_issues["000001"]
    assert result.chip_observations[2].status == "missing"


def test_pages_require_progress_and_confirmed_end(monkeypatch, market):
    monkeypatch.setattr(tushare, "_resolve_config", lambda: ("fixture", "local"))
    def page(*, params, fields, **kwargs):
        i = params["offset"]
        return {"fields": fields.split(","), "items": [[f"{i+1:06}.SZ", DATES[0], *([10] * 7)]],
                "has_more": i == 0}, None
    monkeypatch.setattr(tushare, "_post_tushare_api", page)
    frame, status = chip.chip_snapshot(DATES[0], sync=True)
    assert status == "complete" and len(frame) == 2
    monkeypatch.setattr(tushare, "_post_tushare_api", lambda **kw: page(**{**kw, "params": {"offset": 0}}))
    assert chip.chip_snapshot(DATES[0], sync=True, force=True) == (None, "truncated")
    assert len(chip.chip_snapshot(DATES[0], sync=False)[0]) == 2


@pytest.mark.parametrize(("state", "expected"), [
    ("complete", "not_listed"), ("incomplete", "incomplete"), ("missing", "missing"),
])
def test_no_row_is_not_zero(market, monkeypatch, state, expected):
    from kan.core.enrich_results import fetch_enrichments

    frame = pd.DataFrame(columns=["symbol", "trade_date"])
    frame.attrs["coverage"] = state
    monkeypatch.setattr(sentiment, "fetch_sentiment", lambda **kw: frame)
    data = fetch_enrichments(["000001"], dimensions={"sentiment"}, trade_date=DATES[0], require_source_dates=True)
    section = _metric_evidence("000001", data["000001"]["sentiment"], ResearchDimension.SENTIMENT, DAYS[0])
    assert section.event_status == expected and all(f.value is None for f in section.facts)
    assert (section.freshness == "fresh") == (state == "complete")


def test_revision_keeps_old_observation_and_replay_identifies_source(market, monkeypatch):
    import hashlib

    path = chip._cache_path(DATES[1])
    pd.DataFrame([{"symbol": "000001", "trade_date": DAYS[1], "cost_50pct": 9.}]).to_parquet(path)
    old = path.read_bytes()
    original = hashlib.sha256(old).hexdigest()
    request = program(event="mid > 0", inputs={"mid": {"kind": "chip", "field": "cost_50pct"}})
    assert run_program(request).chip_observations[1].snapshot_sha256 == original
    monkeypatch.setattr(chip, "_pages", lambda *args: (pd.DataFrame([{
        "ts_code": CODE, "trade_date": DATES[1], "cost_50pct": 10.,
    }]), "complete"))
    chip.chip_snapshot(DATES[1], sync=True)
    updated = run_program(request).chip_observations[1]
    assert updated.previous_sha256 == original and updated.revised_rows == 1
    assert updated.snapshot_sha256 == hashlib.sha256(path.read_bytes()).hexdigest() != original
    assert (chip.DATA_DIR / "chip_history" / f"{DATES[1]}_{original}.parquet").read_bytes() == old
