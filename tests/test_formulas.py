"""公式编译和股票 × 交易日矩阵的数值口径。所有输入均为合成数据。"""

import numpy as np
import pytest

from kan.core.formulas import compile_program, evaluate_program


def test_dependencies_history_and_required_sources_are_composed():
    plan = compile_program(
        ["delta"],
        {
            "after": "then(turn, green, 3)", "turn": "cross_above(avg, lag(avg, 1))",
            "green": "delta > 0", "avg": "mean(close, 3)",
            "relative": "industry_excess(delta) - index_return(5)",
        },
        "every(after, 2)", "000001.SH",
    )
    assert plan.uses_index and plan.uses_industry
    assert plan.rules["avg"].history == 2 and plan.rules["turn"].history == 4
    assert plan.rules["after"].history == 7 and plan.event.history == plan.history == 8
    assert not plan.rules["avg"].boolean and plan.rules["turn"].boolean
    assert list(plan.rules).index("turn") < list(plan.rules).index("after")
    boundary = "lag(lag(lag(close, 360), 360), 360)"
    assert compile_program([], {}, f"{boundary} > 0", None).history == 1080
    with pytest.raises(ValueError, match="1080"):
        compile_program([], {}, f"lag({boundary}, 1) > 0", None)


@pytest.mark.parametrize("window", ["0", "-1", "361", "True", "2.5", "1+2", "volume", "close"])
def test_windows_must_be_positive_bounded_integer_literals(window):
    with pytest.raises(ValueError, match="窗口"):
        compile_program([], {}, f"lag(close, {window}) > 0", None)


@pytest.mark.parametrize("source", [
    "print(1)", "close.__class__", "close.sum() > 0", "close[-1] > 0", "close[1:] > 0",
    "mean(close, n=2) > 0", "mean(*close, 2) > 0", "mean(close) > 0", "mean(close, 2, 3) > 0",
    "max(x for x in close) > 0", "(lambda a: a)(close) > 0", "(x := close) > 1",
    "close > 0 if close else False", "close ** 2 > 1", "close & 1", "close > 1e999",
    "close > '1'", "True", "close", "unknown > 1", "close and close > 0",
    "count(close, 2) > 1", "not volume", "mean(close > open, 3) > 0",
    "close > open; close > low", " + ".join(["close"] * 48) + " > 0", "x" * 1025,
])
def test_no_arbitrary_syntax_untyped_expressions_or_oversized_formulas(source):
    with pytest.raises(ValueError):
        compile_program([], {}, source, None)


@pytest.mark.parametrize("name", ["close", "mean", "_hidden", "and", "９test", "ｘ", "a" * 65])
def test_reject_reserved_or_ambiguous_metric_names(name):
    with pytest.raises(ValueError, match="名称"):
        compile_program([name], {}, "close > 1", None)


def test_reject_duplicate_or_cyclic_bindings_and_missing_index():
    with pytest.raises(ValueError, match="重复"):
        compile_program(["delta"], {"delta": "close - open"}, "delta > 1", None)
    with pytest.raises(ValueError, match="循环引用"):
        compile_program([], {"a": "b + 1", "b": "c * 2", "c": "a"}, "a > 0", None)
    with pytest.raises(ValueError, match="benchmark"):
        compile_program([], {}, "index_return(5) > 0", None)


def test_trailing_windows_then_since_boolean_lag_and_crossings():
    close = np.array([[10, 11, 12, 13, 9, 10, 8, 11]], dtype=float)
    plan = compile_program([], {
        "strong": "close > 10", "previous": "lag(strong, 1)", "before": "lag(close, 2)",
        "times": "count(strong, 3)", "all_days": "every(strong, 3)",
        "some_days": "any_of(strong, 3)", "age": "since(strong, 3)",
        "ordered": "then(strong, close >= 10, 2)", "above": "cross_above(close, 10)",
        "below": "cross_below(close, 10)", "avg": "mean(close, 3)",
        "bottom": "lowest(close, 3)", "top": "highest(close, 3)",
        "distance": "abs(-(close - 10) * 2 / +2)",
    }, "(10 <= close < 13 and not strong) or (strong and close >= 12)", None)
    result, events, peers = evaluate_program(plan, {"close": close}, [None], None)
    n = np.nan
    expected = {
        "previous": [n, 0, 1, 1, 1, 0, 0, 0],
        "before": [n, n, 10, 11, 12, 13, 9, 10],
        "times": [n, n, 2, 3, 2, 1, 0, 1],
        "all_days": [n, n, 0, 1, 0, 0, 0, 0],
        "some_days": [n, n, 1, 1, 1, 1, 0, 1],
        "age": [n, n, 0, 0, 1, 2, n, 0],
        "ordered": [n, n, 1, 1, 0, 1, 0, 0],
        "above": [n, 1, 0, 0, 0, 0, 0, 1],
        "below": [n, 0, 0, 0, 1, 0, 1, 0],
        "avg": [n, n, 11, 12, 34 / 3, 32 / 3, 9, 29 / 3],
        "bottom": [n, n, 10, 11, 9, 9, 8, 8],
        "top": [n, n, 12, 13, 13, 13, 10, 11],
        "distance": [0, 1, 2, 3, 1, 0, 2, 1],
    }
    for name, values in expected.items():
        np.testing.assert_allclose(result[name][0], values, err_msg=name)
    np.testing.assert_equal(events[0], [1, 0, 1, 1, 0, 1, 0, 0])
    assert not peers


def test_unknown_values_and_zero_division_are_not_false_or_zero():
    plan = compile_program(["x"], {
        "ratio": "1 / x", "known": "ratio != 0", "times": "count(known, 2)",
    }, "not known", None)
    n = np.nan
    values = {"close": np.ones((1, 5)), "x": np.array([[1, 0, n, 4, 5]])}
    result, events, _ = evaluate_program(plan, values, [None], None)
    np.testing.assert_allclose(result["ratio"][0], [1, n, n, .25, .2])
    np.testing.assert_equal(result["times"][0], [n, n, n, n, 2])
    np.testing.assert_equal(events[0], [0, n, n, 0, 0])


@pytest.mark.parametrize(("step", "condition"), [
    ("x", "mean(expr, 2) > 0"),
    ("index_return(1)", "mean(expr, 2) > 0"),
    ("1 > 0", "every(expr, 2)"),
    ("lag(close, 1)", "lag(expr, 1) > 0"),
])
def test_naming_an_expression_does_not_change_missing_day_semantics(step, condition):
    values = {"close": np.array([[10., np.nan, 12., 13.]]), "x": np.array([[1., 2., 3., 4.]])}
    index = np.array([10., 11., 12., 13.])
    named = compile_program(["x"], {"expr": step}, condition, "000001.SH")
    inline = compile_program(["x"], {}, condition.replace("expr", step), "000001.SH")
    _, first, _ = evaluate_program(named, values, [None], index)
    _, second, _ = evaluate_program(inline, values, [None], index)
    assert np.isnan(first[0, 2])
    np.testing.assert_equal(first, second)


def test_scope_and_industry_use_each_days_valid_members_include_ties_and_exclude_singletons():
    plan = compile_program(["x"], {
        "spread": "scope_excess(x)", "ranked": "scope_percentile(x)",
        "group": "industry_excess(x)", "group_rank": "industry_percentile(x)",
    }, "group_rank >= 50", None)
    n = np.nan
    close = np.array([[10, 20, 20, 40, 60], [30, n, 10, 20, 60], [n, 20, n, n, n]]).T
    values = {"close": close, "x": np.nan_to_num(close, nan=999)}
    result, events, sizes = evaluate_program(plan, values, ["A", "A", "A", "B", None], None)
    np.testing.assert_allclose(result["spread"].T[:2], [[-10, 0, 0, 20, 40], [5, n, -15, -5, 35]])
    np.testing.assert_allclose(result["ranked"].T[:2], [
        [0, 37.5, 37.5, 75, 100], [200 / 3, n, 0, 100 / 3, 100],
    ])
    assert np.isnan(result["ranked"][:, 2]).all()
    np.testing.assert_equal(result["group"].T[0], [-10, 0, 0, n, n])
    np.testing.assert_equal(result["group_rank"].T[0], [0, 75, 75, n, n])
    np.testing.assert_equal(events.T[:2], [[0, 1, 1, n, n], [1, n, 0, n, n]])
    np.testing.assert_equal(sizes["scope_percentile(x)"], [[5, 4, 1]] * 5)
    np.testing.assert_equal(sizes["industry_excess(x)"].T, [
        [3, 3, 3, 1, 0], [2, 2, 2, 1, 0], [1, 1, 1, 0, 0],
    ])


def test_index_requires_full_history_and_future_rows_cannot_change_the_past():
    plan = compile_program([], {
        "benchmark_move": "index_return(2)", "peer": "scope_excess(close)",
        "position": "mean(peer, 2)", "positive": "position > 0",
    }, "then(positive, benchmark_move > 0, 1)", "000001.SH")
    close = np.array([[12, 11, 13, 9, 10, 11, 999], [8, 10, 14, 8, 5, 13, 1]], dtype=float)
    index = np.array([100, 110, 121, np.nan, 130, 143, 157.3])
    full, events, sizes = evaluate_program(plan, {"close": close}, [None, None], index)
    n = np.nan
    np.testing.assert_allclose(full["benchmark_move"], [[n, n, 21, n, n, n, 21]] * 2)
    assert events[0, 2] == 1 and events[1, 2] == 0
    for cutoff in (3, 5):
        partial, earlier, counts = evaluate_program(
            plan, {"close": close[:, :cutoff]}, [None, None], index[:cutoff],
        )
        np.testing.assert_equal(events[:, :cutoff], earlier)
        for key, value in partial.items():
            np.testing.assert_allclose(full[key][:, :cutoff], value)
        for key, value in counts.items():
            np.testing.assert_equal(sizes[key][:, :cutoff], value)
