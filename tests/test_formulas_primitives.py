"""合成日线核验通用算子的类型、可见窗口和分母。"""

import numpy as np
import pytest

from kan.core.formulas import FUNCTIONS, compile_program, evaluate_program


def test_catalog_types_lookback_and_sources_are_consistent():
    assert {
        "scope_share(b)", "industry_share(b)", "scope_mean(x)", "industry_mean(x)",
        "scope_rank(x,b)", "industry_rank(x,b)", "where(b,x,y)", "value_when(x,b,n)",
        "sum_of(x,n)", "median(x,n)", "stdev(x,n)", "percentile(x,n)", "atr(n)", "corr(x,y,n)",
    } <= FUNCTIONS.keys()
    plan = compile_program([], {
        "selected": "lag(close > open, 7)",
        "price": "value_when(atr(4), selected, 3)",
        "ranked": "industry_rank(where(selected, price, close), close > index_return(5))",
        "relation": "corr(ranked, lag(volume, 10), 5)",
    }, "then(selected, relation > 0, 3)", "000300.SH")
    assert plan.uses_industry and plan.uses_index
    assert plan.rules["selected"].boolean and not plan.rules["price"].boolean
    assert plan.rules["price"].history == plan.rules["ranked"].history == 9
    assert plan.rules["relation"].history == plan.event.history == plan.history == 14
    assert compile_program([], {}, "atr(360) > 0", None).history == 360
    with pytest.raises(ValueError, match="1080"):
        compile_program([], {}, "lag(lag(lag(atr(1), 360), 360), 360) > 0", None)


@pytest.mark.parametrize("source", [
    "where(close, 1, 2)", "where(close > open, close > 0, 1)", "where(close > 0, 0, close > 0)",
    "scope_share(1)", "industry_mean(close > open)", "scope_rank(close, volume)",
    "industry_rank(close > open, 1 > 0)", "scope_rank(close)", "value_when(close, open, 3)",
    "value_when(close > open, close, 3)", "value_when(close, close > open, -1)",
    "sum_of(close, 361)", "median(close, True)", "percentile(close, 1)", "stdev(close, 1)",
    "corr(close, volume, 1)", "corr(close, volume > 0, 3)", "atr(0)", "atr(close)",
    "where(close > 1, 1, open.__class__)", "where(1 > 0, 1, dangerous())",
])
def test_wrong_arguments_are_rejected_before_evaluation(source):
    with pytest.raises(ValueError):
        compile_program([], {}, f"{source} > 0", None)


def test_fund_returns_require_an_etf_and_a_continuous_adjusted_price_series():
    assert "etf_return(n)" in FUNCTIONS
    for name, reference in (
        ("index_return", "ETF:510300.SH"), ("etf_return", "000300.SH"), ("etf_return", None),
    ):
        with pytest.raises(ValueError, match="benchmark"):
            compile_program([], {}, f"{name}(2) > 0", reference)
    plan = compile_program([], {"base": "etf_return(2)"}, "base > 0", "ETF:510300.SH")
    assert plan.uses_index and plan.history == 2
    n = np.nan
    adjusted = np.array([10, 11, 12, n, 10, 11, 9])
    result, events, _ = evaluate_program(plan, {"close": np.ones((2, 7))}, [None, None], adjusted)
    np.testing.assert_allclose(result["base"], [[n, n, 20, n, n, n, -10]] * 2)
    np.testing.assert_equal(events, [[n, n, 1, n, n, n, 0]] * 2)


def test_scope_and_industry_statistics_and_filtered_competition_ranks():
    n = np.nan
    x = np.array([[10, 10, 5, 90, 100], [n, 5, 7, 8, 9], [2, 3, 4, 5, 6], [n] * 5]).T
    condition = np.array([[1, 1, 1, 1, 0], [1, 0, n, 1, 0], [0] * 5, [n] * 5]).T
    values = {"close": np.ones_like(x), "x": x, "v": condition}
    plan = compile_program(["x", "v"], {
        "include": "v > 0", "share": "scope_share(include)", "average": "scope_mean(x)",
        "sector_share": "industry_share(include)", "sector_mean": "industry_mean(x)",
        "order": "scope_rank(x, include)", "local_order": "industry_rank(x, include)",
    }, "order <= 2", None)
    result, events, counts = evaluate_program(plan, values, ["A", "A", "A", "B", None], None)
    np.testing.assert_allclose(result["share"], [[80, 50, 0, n]] * 5)
    np.testing.assert_allclose(result["average"], [[43, 7.25, 4, n]] * 5)
    np.testing.assert_allclose(result["sector_share"], [[100, 50, 0, n]] * 3 + [[100, 100, 0, n], [n] * 4])
    np.testing.assert_allclose(result["sector_mean"], [[25 / 3, 6, 3, n]] * 3 + [[90, 8, 5, n], [n] * 4])
    np.testing.assert_equal(result["order"].T, [
        [2, 2, 4, 1, n], [n, n, n, 1, n], [n] * 5, [n] * 5,
    ])
    np.testing.assert_equal(result["local_order"].T[0], [1, 1, 3, 1, n])
    np.testing.assert_equal(events.T[0], [1, 1, 0, 1, n])
    np.testing.assert_equal(counts["scope_rank(x, include)"], [[4, 1, 0, 0]] * 5)
    np.testing.assert_equal(counts["industry_rank(x, include)"].T[1], [0, 0, 0, 1, 0])
    np.testing.assert_equal(counts["industry_share(include)"].T[1], [2, 2, 2, 1, 0])
    np.testing.assert_equal(counts["scope_mean(x)"], [[5, 4, 5, 0]] * 5)
    np.testing.assert_equal(counts["scope_share(include)"], [[5, 4, 5, 0]] * 5)


@pytest.mark.parametrize("group", ["scope", "industry"])
def test_share_preserves_exact_percentage_boundaries_for_comparisons_and_buckets(group):
    prices = np.full((100, 2), 10.)
    opening = np.where(np.arange(100)[:, None] < [29, 7], 9., 11.)
    plan = compile_program([], {"pct": f"{group}_share(close > open)"}, "pct >= 29 or pct <= 7", None)
    result, events, _ = evaluate_program(plan, {"close": prices, "open": opening}, ["A"] * 100, None)
    np.testing.assert_equal(result["pct"], [[29., 7.]] * 100)
    np.testing.assert_equal(events, np.ones((100, 2)))


def test_selection_uses_only_the_chosen_value_and_last_occurrence_never_falls_back():
    n = np.nan
    values = {
        "close": np.ones((1, 10)),
        "v": np.array([[1, 0, 0, 1, 1, 0, 0, n, 1, 0]]),
        "x": np.array([[3, n, 5, 6, n, 7, 8, 9, 10, 11]]),
    }
    plan = compile_program(["x", "v"], {
        "selected": "where(v > 0, x, 0)", "inverse": "where(v > 0, x, 1 / v)",
        "last": "value_when(x, v > 0, 2)", "total": "sum_of(selected, 2)",
    }, "last > 0", None)
    result, _, _ = evaluate_program(plan, values, [None], None)
    np.testing.assert_equal(result["selected"][0], [3, 0, 0, 6, n, 0, 0, n, 10, 0])
    np.testing.assert_equal(result["inverse"][0], [3, n, n, 6, n, n, n, n, 10, n])
    np.testing.assert_equal(result["last"][0], [n, 3, n, 6, n, n, n, n, n, 10])
    np.testing.assert_equal(result["total"][0], [n, 3, 0, 6, n, n, 0, n, n, 10])


def test_time_statistics_need_full_windows_and_use_last_observation_average_rank():
    n = np.nan
    values = {"close": np.array([[1, 3, 3, 7, n, 9, 11, 13]])}
    plan = compile_program([], {
        "q": "percentile(close, 3)", "mid": "median(close, 3)", "sigma": "stdev(close, 3)",
        "sum3": "sum_of(close, 3)", "same": "corr(close, close, 3)",
    }, "q == 100", None)
    result, events, _ = evaluate_program(plan, values, [None], None)
    np.testing.assert_equal(result["q"][0], [n, n, 75, 100, n, n, n, 100])
    np.testing.assert_equal(result["mid"][0], [n, n, 3, 3, n, n, n, 11])
    np.testing.assert_allclose(result["sigma"][0], [n, n, np.sqrt(4 / 3), np.sqrt(16 / 3), n, n, n, 2])
    np.testing.assert_equal(result["sum3"][0], [n, n, 7, 13, n, n, n, 33])
    np.testing.assert_equal(result["same"][0], [n, n, 1, 1, n, n, n, 1])
    np.testing.assert_equal(events[0], [n, n, 0, 1, n, n, n, 1])


def test_correlation_is_centered_handles_constants_and_uses_both_inputs():
    n = np.nan
    values = {
        "close": np.array([[1, 2, 3, 3, 3, 4, 5, 6]], dtype=np.int64) + 10**12,
        "volume": np.array([[3., 2., 1., 1., 2., n, 5., 6.]]),
    }
    plan = compile_program([], {
        "r": "corr(close, volume, 3)", "sigma": "stdev(close, 3)",
        "constant": "corr(close, 0.1, 3)",
    }, "r < 0", None)
    result, _, _ = evaluate_program(plan, values, [None], None)
    np.testing.assert_allclose(result["r"][0], [n, n, -1, -1, n, n, n, n])
    np.testing.assert_equal(result["sigma"][0, [2, 4, 7]], [1, 0, 1])
    assert np.isnan(result["constant"]).all()


def test_atr_includes_gaps_from_yesterday_requires_n_plus_one_sessions():
    n = np.nan
    values = {
        "close": np.array([[10, 15, 12, n, 9, 10, 10]]),
        "high": np.array([[11, 16, 14, 13, 10, 12, 11]]),
        "low": np.array([[9, 14, 11, 10, 8, 10, 9]]),
    }
    plan = compile_program([], {"tr": "atr(1)", "avg": "atr(2)"}, "avg > 0", None)
    result, _, _ = evaluate_program(plan, values, [None], None)
    np.testing.assert_equal(result["tr"][0], [n, 6, 4, n, n, 3, 2])
    np.testing.assert_equal(result["avg"][0], [n, n, 5, n, n, n, 2.5])
    assert values["high"][0, 3] == 13


def test_partial_histories_never_include_future_observations():
    rng = np.random.default_rng(7)
    close = rng.uniform(10, 20, (4, 30))
    close[1, 6] = np.nan
    values = {"close": close, "volume": rng.uniform(0, 10, close.shape), "low": close - 1, "high": close + 1}
    plan = compile_program([], {
        "flag": "close > 12", "ranked": "scope_rank(volume, flag)",
        "share": "industry_share(flag)", "sample": "value_when(close, flag, 4)",
        "q": "percentile(close, 3)", "prior": "lag(atr(3), 1)",
        "coef": "corr(where(flag, volume, 0), close, 5)", "s": "stdev(scope_mean(volume), 5)",
    }, "q >= 50 and share > 20", None)
    industries = ["A", "A", "B", None]
    full, events, counts = evaluate_program(plan, values, industries, None)
    for end in (1, 5, 7, 15):
        cut, past, sizes = evaluate_program(
            plan, {key: val[:, :end] for key, val in values.items()}, industries, None,
        )
        np.testing.assert_equal(past, events[:, :end])
        for name in cut:
            np.testing.assert_allclose(cut[name], full[name][:, :end])
        for name in sizes:
            np.testing.assert_equal(sizes[name], counts[name][:, :end])
