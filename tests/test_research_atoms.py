"""双参数指标、单日事件以及历史证据与当前筛选的一致性。"""
from typing import get_args

import numpy as np
import pandas as pd
import pytest

from kan.domain.market_study import SECONDARY_PARAMETERS, StudyColumn, StudyField, StudyQuery
from kan.service import market_study as study
from kan.service import trend_search as trend
from kan.service.experiments import ExperimentRequest, run_experiment
from kan.storage import paths


def quotes(prices):
    return pd.DataFrame({
        "date": pd.bdate_range("2026-01-05", periods=len(prices)), "open": prices,
        "close": prices, "high": prices, "low": prices, "volume": 1.0,
    })


def test_catalog_parameters_and_history_lengths():
    catalog = {item["field"]: item for item in study.FIELD_CATALOG}
    assert set(catalog) == set(get_args(StudyField))
    assert {key for key, item in catalog.items() if "secondary" in item} == set(SECONDARY_PARAMETERS)
    for name, count in [
        ("ma_spread_pct", 8), ("ma_change_pct", 11), ("past_return_pct", 12),
        ("return_ex_top_pct", 9), ("positive_segments", 25),
    ]:
        item = StudyColumn(field=name, window=8, secondary=3)
        assert item.key == f"{name}.8.3" and item.history_bars == count
        with pytest.raises(ValueError):
            StudyColumn(field=name, window=8)
    for field, window, second in [
        ("ma_spread_pct", 3, 3), ("ma_spread_pct", 3, 1), ("positive_segments", 2, 1),
        ("positive_segments", 19, 60), ("return_ex_top_pct", 2, 2), ("ma_close", 5, 2),
        ("ma_change_pct", 2, 0), ("return_pct", 1, None),
    ]:
        with pytest.raises(ValueError):
            StudyColumn(field=field, window=window, secondary=second)


def test_distinct_windows_ties_missing_days_and_no_future_returns():
    prices = np.array([10, 11, 13, 11, 12, 11, 13, 12, 14, 10, 11, 12, 15, 18.])
    q = quotes(prices)
    days = q.date.dt.date.tolist()
    fields = [
        ("ma_spread_pct", 3, 5), ("ma_spread_pct", 3, 7), ("ma_change_pct", 5, 2),
        ("positive_segments", 3, 3), ("past_return_pct", 4, 5),
        ("return_ex_top_pct", 6, 1), ("return_ex_top_pct", 6, 2),
        ("return_ex_top_pct", 6, 5), ("return_ex_top2_pct", 6),
    ]
    actual, _ = study.calculate_metrics(study.prepare_history(q, days), fields)
    for end in range(10, len(prices) + 1):
        close = prices[:end]
        row = actual.iloc[end - 1]
        for span in (5, 7):
            assert row[f"ma_spread_pct.3.{span}"] == pytest.approx((close[-3:].mean()/close[-span:].mean()-1)*100)
        assert row["ma_change_pct.5.2"] == pytest.approx((close[-5:].mean()/close[-7:-2].mean()-1)*100)
        assert row["past_return_pct.4.5"] == pytest.approx((close[-6]/close[-10]-1)*100)
        assert row["positive_segments.3.3"] == sum(close[-1-j]>close[-4-j] for j in (0, 3, 6))
        for count in (1, 2, 5):
            expected = np.prod(np.sort(close[-6:]/close[-7:-1])[:-count])
            assert row[f"return_ex_top_pct.6.{count}"] == pytest.approx((expected - 1) * 100)
        assert row["return_ex_top2_pct.6"] == row["return_ex_top_pct.6.2"]
    assert actual["positive_segments.3.3"].iloc[:9].isna().all()
    gaps, _ = study.calculate_metrics(study.prepare_history(q.drop(index=9), days), fields)
    assert gaps.iloc[-1]["past_return_pct.4.5"] == actual.iloc[-1]["past_return_pct.4.5"]
    assert gaps.iloc[-1].drop(["change_pct", "past_return_pct.4.5"]).isna().all()
    flat = quotes([7.0] * len(days))
    constant, _ = study.calculate_metrics(study.prepare_history(flat, days), fields)
    assert constant.iloc[-1].eq(0).all()


def test_events_free_turnover_and_dual_windows_across_current_history_and_snapshot(tmp_path, monkeypatch):
    prices = [10., 12., 11., 12., 13., 14., 15., 16., 17., 18.]
    frame = quotes(prices)
    days = frame.date.dt.date.tolist()
    code = "000001"
    monkeypatch.setattr(paths, "BASE_DIR", tmp_path)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    monkeypatch.setattr("kan.data.ohlc_history.DATA_DIR", tmp_path)
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda _: frame)
    monkeypatch.setattr(trend, "_industries", lambda: {})
    for service in [trend, study]:
        monkeypatch.setattr(service, "resolve_study_members", lambda *_: [(code, "样本")])
        monkeypatch.setattr(service, "resolve_market_calendar", lambda cutoff, **kwargs: (days, cutoff or days[-1]))

    def events(day, columns, *, sync):
        assert not sync
        return pd.DataFrame({"symbol": [code], "top_list_seen": [int(day == days[-2])],
                             "hm_detail_seen": [0], "limit_up_touched": [int(day == days[-1])]})

    def rates(day, columns, *, sync):
        assert not sync
        return pd.DataFrame({"symbol": [code], "turnover_rate_f": [days.index(day)], "turnover_rate": [1]})

    monkeypatch.setattr("kan.data.market_events.exact_market_events", events)
    monkeypatch.setattr("kan.data.metrics.exact_market_metrics", rates)
    rules = [
        {"field": "top_list_days", "window": 3, "operator": "eq", "value": 1},
        {"field": "hm_detail_days", "window": 3, "operator": "eq", "value": 0},
        {"field": "limit_up_touch_days", "window": 1, "operator": "eq", "value": 1},
        {"field": "free_turnover_max_pct", "window": 3, "operator": "gt", "value": 1},
        {"field": "free_turnover_mean_pct", "window": 3, "operator": "gt", "value": 1},
        {"field": "ma_spread_pct", "window": 2, "secondary": 3, "operator": "gt", "value": 0},
    ]
    req = trend.TrendSearchQuery(conditions=rules, compare_to="previous_session")
    screen = trend.search_trends(req)
    actual = screen.rows[0].values
    assert screen.comparison.coverage.entered == 1
    assert actual["free_turnover_mean_pct.3"] == 8 and actual["free_turnover_max_pct.3"] == 9
    assert actual["top_list_days.3"] == 1 and actual["limit_up_touch_days.1"] == 1
    previous = trend.trend_search_evidence(req, code, days[-2])
    assert previous.conditions[2].actual == 0 and previous.conditions[3].actual == 8
    experiment = run_experiment(ExperimentRequest(variants=[{"name": "一组", "conditions": rules}]))
    assert experiment.union_codes == [code]
    query = StudyQuery(codes=[code], conditions=rules, lookback_days=5, sample_policy="every")
    result = study.run_study(query)
    assert result.current_matches[0].values == {c.key: actual[c.key] for c in req.conditions}
    monkeypatch.setattr("kan.data.metrics.exact_market_metrics", lambda *_: pytest.fail("重新取数"))
    monkeypatch.setattr("kan.data.market_events.exact_market_events", lambda *_: pytest.fail("重新取数"))
    snapshot = study.study_evidence(result.run_id, code, days[-1])
    assert [check.actual for check in snapshot.conditions] == [actual[c.key] for c in req.conditions]


def test_discover_metrics_through_cli_mcp_and_same_catalog():
    import json

    from typer.testing import CliRunner

    from kan.cli import app
    from kan.mcp.server import TOOLS

    result = CliRunner().invoke(app, ["schema", "--section", "metrics", "--format", "json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["metrics"]["fields"] == study.FIELD_CATALOG
    assert "metrics" in TOOLS["kan_schema"].input_schema["properties"]["section"]["enum"]
    assert "ma_spread_pct" in CliRunner().invoke(app, ["schema", "--section", "metrics"]).stdout
