"""用可手算的独立事件验证成交假设、成本和分母。"""

from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from kan.core.execution import ExecutionSimulator, build_execution
from kan.data import market_events, ohlc_history, tushare
from kan.data.execution import ExecutionFacts, execution_plan
from kan.domain.execution import ExecutionOptions
from kan.domain.programs import ResearchProgram

DAYS = [date(2025, 6, n) for n in (9, 10, 11, 12)]
ASSUMPTIONS = {
    "shares": 100, "max_participation_pct": 1, "commission_bps": 2, "min_commission": 5,
    "stamp_tax_bps": 5, "slippage_bps": 3, "transfer_bps": 1,
}


def _simulator():
    def panel(x):
        return np.full((1, 4), x, dtype=float)

    facts = ExecutionFacts(
        opening=panel(10), closing=panel(11), volume=panel(100), factor=panel(1),
        upper=panel(12), lower=panel(8), suspended=panel(0),
    )
    return ExecutionSimulator(ExecutionOptions(**ASSUMPTIONS), [1, 2, 5], DAYS, facts)


def test_share_roundoff_neither_blocks_exact_capacity_nor_creates_a_positive_return():
    sim = _simulator()
    options = ExecutionOptions(**{
        key: value if key in {"shares", "max_participation_pct"} else 0
        for key, value in ASSUMPTIONS.items()
    })
    sim = ExecutionSimulator(options, sim.windows, sim.points, sim.facts)
    sim.facts.opening[0, 1] = 11
    sim.facts.closing[0, 2] = 10
    sim.facts.factor[0, 1:3] = [1.2, 1.32]
    sim.facts.volume[0, 2] = 110
    paths = sim.paths(0, 0)
    assert paths[1].status == "complete"
    assert paths[1].gross_pct == paths[1].net_pct == 0
    stats = sim.accumulator()
    stats.add(paths)
    assert stats.summaries()[1].positive_ratio_pct == 0
    sim.facts.volume[0, 2] = 109.99
    assert sim.paths(0, 0)[1].reason == "exit_participation"


def test_costs_use_unadjusted_prices_and_adjusted_equivalent_units():
    sim = _simulator()
    # 中途一拆二，模拟名义金额从 1000 到 1100，未变化的末日股数会造成错误净值。
    sim.facts.closing[0, 2] = 5.5
    sim.facts.factor[0, 2] = 2
    sim.facts.lower[0, 2] = 5
    sim.facts.volume[0, 2] = 200
    one, two, five = sim.paths(0, 0)
    assert one.status == "blocked" and one.reason == "t_plus_one"
    assert five.status == "pending" and five.exit_date is None
    assert two.status == "complete"
    assert two.entry_date == DAYS[1] and two.exit_date == DAYS[2]
    assert two.entry_open == 10 and two.exit_close == 5.5
    assert two.equivalent_exit_shares == 200
    assert two.entry_commission == 5 and two.exit_commission == 5
    assert two.slippage == pytest.approx(0.63) and two.transfer_fee == pytest.approx(0.21)
    assert two.stamp_tax == pytest.approx(0.55)
    assert two.gross_pct == pytest.approx(10)
    assert two.net_pct == pytest.approx((1094.01 / 1005.40 - 1) * 100)
    assert two.cost_pct == pytest.approx(two.gross_pct - two.net_pct)
    # 事件后的更远日期的因子不能影响本窗口。
    sim.facts.factor[0, -1] = 6
    assert two == sim.paths(0, 0)[1]
    sim.facts.volume[0, 2] = 199
    assert sim.paths(0, 0)[1].reason == "exit_participation"


@pytest.mark.parametrize(("field", "k", "value", "status", "reason"), [
    ("opening", 1, 12, "blocked", "entry_upper_limit"),
    ("closing", 2, 8, "blocked", "exit_lower_limit"),
    ("volume", 1, 0, "blocked", "entry_no_volume"),
    ("volume", 1, 99, "blocked", "entry_participation"),
    ("suspended", 2, 1, "blocked", "exit_suspension"),
    ("suspended", 1, np.nan, "missing", "entry_suspension"),
    ("factor", 2, np.nan, "missing", "exit_quote"),
    ("upper", 1, np.nan, "missing", "entry_limits"),
    ("volume", 2, np.nan, "missing", "exit_quote"),
    ("lower", 2, 12, "missing", "exit_limits"),
])
def test_execution_distinguishes_constraints_from_missing_evidence(field, k, value, status, reason):
    sim = _simulator()
    getattr(sim.facts, field)[0, k] = value
    result = sim.paths(0, 0)[1]
    assert (result.status, result.reason) == (status, reason)
    assert result.net_pct is None


def test_summary_uses_matched_denominators_and_never_counts_unfinished_windows():
    sim = _simulator()
    stats = sim.accumulator()
    paths = sim.paths(0, 0)
    stats.add(paths)
    sim.facts.suspended[0, 2] = 1
    stats.add(sim.paths(0, 0))
    sim.facts.suspended[0, 2] = np.nan
    stats.add(sim.paths(0, 0))
    stats.add(sim.paths(0, 2))
    one, two, five = stats.summaries()
    assert one.blocked_reasons == {"t_plus_one": 4} and one.mean_net_pct is None
    assert two.total == 4 and two.complete == two.pending == two.missing == two.blocked == 1
    assert two.blocked_reasons == two.missing_reasons == {"exit_suspension": 1}
    assert two.mean_gross_pct == pytest.approx(10)
    assert two.mean_net_pct == paths[1].net_pct and two.positive_ratio_pct == 100
    assert five.pending == 4 and five.positive_ratio_pct is None


def test_explicit_sync_validates_limit_columns_and_keeps_empty_halt_days(tmp_path, monkeypatch):
    monkeypatch.setattr(market_events, "DATA_DIR", tmp_path)
    monkeypatch.setattr(ohlc_history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tushare, "_resolve_config", lambda: ("isolated", "test"))
    calls = []

    def fetch(*, api_name, params, fields, **_):
        td = params["trade_date"]
        calls.append((api_name, td))
        items = [[td, "000001.SZ", 12, 8]] if api_name == "stk_limit" else []
        return {"fields": fields.split(","), "items": items}, None

    monkeypatch.setattr(tushare, "_post_tushare_api", fetch)
    for day in DAYS[1:3]:
        td = day.strftime("%Y%m%d")
        quote = pd.DataFrame([{
            "ts_code": "000001.SZ", "trade_date": td, "open": 10, "close": 11,
            "vol": 100, "adj_factor": 1, "up_limit": 12,
        }])
        quote.to_parquet(ohlc_history._facts_path(td))
        quote[["ts_code", "trade_date", "up_limit"]].to_parquet(market_events._path("stk_limit", td))

    program = ResearchProgram(
        event="close > open", execution=ExecutionOptions(**ASSUMPTIONS),
        paths={"windows": [1, 2, 5]}, analysis={"sample_dates": [DAYS[0]]},
    )
    assert [s.missing_dates for s in execution_plan(program, DAYS)] == [DAYS[1:3]] * 2
    assert build_execution(program, ["000001"], DAYS, {}, sync=False).paths(0, 0)[1].status == "missing"
    assert not calls
    result = build_execution(program, ["000001"], DAYS, {}, sync=True).paths(0, 0)[1]
    assert result.status == "complete" and len(calls) == 4
    assert [s.missing_dates for s in execution_plan(program, DAYS)] == [[], []]
    assert build_execution(program, ["000001"], DAYS, {}, sync=False).paths(0, 0)[1] == result
    assert len(calls) == 4
    with pytest.raises(ValueError, match="缺少对应交易日"):
        market_events._snapshot(pd.DataFrame(columns=["trade_date", "ts_code", "suspend_type"]), "suspend_d", "20250611")


def test_invalid_assumptions_and_absent_windows_fail_before_data_access():
    for bad in ({"shares": True}, {"max_participation_pct": 101}, {"slippage_bps": -1}):
        with pytest.raises(ValidationError):
            ExecutionOptions(**{**ASSUMPTIONS, **bad})
    with pytest.raises(ValidationError, match=r"需要指定 paths\.windows"):
        ResearchProgram(event="close > open", execution=ExecutionOptions(**ASSUMPTIONS))


def test_next_open_uses_exit_auction_but_not_that_sessions_low():
    sim = _simulator()
    sim.options = ExecutionOptions(**ASSUMPTIONS, exit_at="next_open")
    sim.facts.opening[0, 2] = 11
    sim.adjusted = {"open": sim.facts.opening, "low": np.array([[10., 9., 2., 1.]])}
    path = sim.paths(0, 0)[0]
    assert path.exit_date == DAYS[2] and path.exit_open == 11 and path.exit_close is None
    assert path.gross_pct == 10 and path.holding_low_pct == -10 and path.net_pct < path.gross_pct
    assert sim.paths(0, 2)[0].status == "pending"
    sim.facts.opening[0, 2] = 8
    assert sim.paths(0, 0)[0].reason == "exit_lower_limit"
    sim.facts.suspended[0, 2] = np.nan
    stats = sim.accumulator()
    stats.add(sim.paths(0, 0))
    assert stats.summaries()[0].missing_dates == [DAYS[2]]
