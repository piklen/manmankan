"""市值与换手率按交易日核对，隔离行情源并保留历史证据。"""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from kan.data import metrics
from kan.domain.market_study import StudyCondition, StudyQuery
from kan.service import market_study as study
from kan.storage import paths

FIELDS = [
    ("market_cap_yi", None),
    ("turnover_rate", None),
    ("turnover_sum_pct", 3),
    ("turnover_mean_pct", 3),
]


@pytest.fixture
def days(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "BASE_DIR", tmp_path)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    monkeypatch.setattr(metrics, "DATA_DIR", tmp_path)
    monkeypatch.setattr("kan.data.ohlc_history.DATA_DIR", tmp_path)
    monkeypatch.setattr(metrics, "default_metrics_chain", lambda: pytest.fail("unexpected network"))
    monkeypatch.setattr(
        metrics, "_load_latest_available_metrics", lambda *_: pytest.fail("wrong day")
    )
    return pd.bdate_range("2026-01-05", periods=10).date.tolist()


def _write(day, rates=(1.0, 2.0), *, dates=None, caps=(2_500_000, 5_000_000)):
    path = metrics._metrics_cache_path(day.strftime("%Y%m%d"))
    pd.DataFrame(
        {
            "symbol": ["000001", "000002"],
            "trade_date": dates or [day, day],
            "total_mv": caps,
            "turnover_rate": rates,
        }
    ).to_parquet(path)
    return path


def _bars(days):
    return pd.DataFrame(
        {
            "date": days,
            "open": 10.0,
            "high": 11.0,
            "low": 9.0,
            "close": 10.0,
            "volume": 5.0,
        }
    )


def test_field_validation_and_windows():
    catalog = {item["field"]: item for item in study.FIELD_CATALOG}
    for field, window in FIELDS:
        condition = StudyCondition(field=field, operator="gt", value=0, window=window)
        assert condition.history_bars == (window or 1)
        assert catalog[field]["window"] == (window is not None)
        assert catalog[field]["unit"] == ("亿元" if field == "market_cap_yi" else "%")
        with pytest.raises(ValueError, match="窗口"):
            StudyCondition(field=field, operator="gt", value=0, window=None if window else 5)


def test_only_required_days_loaded_once_and_aligned_with_each_frame(days, monkeypatch):
    frame = study.prepare_history(_bars(days), days)
    for index, day in enumerate(days):
        _write(day, rates=(index, index + 1), dates=[day.strftime("%Y%m%d")] * 2)
    calls = []
    original = metrics._load_metrics_cache

    def record(path):
        calls.append(path.name)
        return original(path)

    monkeypatch.setattr(metrics, "_load_metrics_cache", record)
    reader = study.with_market_metrics(
        lambda _: frame,
        FIELDS,
        days,
        points=[days[-1], days[2], days[-1]],
    )
    first, _ = study.calculate_metrics(reader("000001"), FIELDS)
    second, _ = study.calculate_metrics(reader("000002"), FIELDS)
    assert calls == [f"metrics_{day:%Y%m%d}.parquet" for day in days[:3] + days[-3:]]
    assert "turnover_rate" not in frame
    assert first.market_cap_yi.iloc[-1] == 250
    assert second.market_cap_yi.iloc[-1] == 500
    assert first.turnover_rate.iloc[0] == 0
    assert first["turnover_mean_pct.3"].iloc[2] == 1
    assert first["turnover_sum_pct.3"].iloc[-1] == 24
    assert second["turnover_sum_pct.3"].iloc[-1] == 27
    assert pd.isna(first["turnover_sum_pct.3"].iloc[-2])
    assert reader("000003").turnover_rate.isna().all()
    assert reader("000001").turnover_rate.isna().sum() == 4


def test_wrong_date_gap_bad_values_and_invalid_quote_cannot_pass(days):
    frame = study.prepare_history(_bars(days).drop(index=7), days)
    _write(days[0])
    _write(days[1], dates=[days[0], days[1]])
    _write(days[2])
    # 第四天缺整张截面。
    _write(days[4], rates=(None, 2.0), caps=(0, 1.0))
    _write(days[5], rates=(-1.0, 2.0))
    _write(days[6], rates=(float("inf"), 2.0))
    for day in days[7:]:
        _write(day)
    reader = study.with_market_metrics(lambda _: frame, FIELDS, days)
    first, bounds = study.calculate_metrics(reader("000001"), FIELDS)
    second, _ = study.calculate_metrics(reader("000002"), FIELDS)
    assert first.turnover_rate.isna().tolist() == [
        False,
        True,
        False,
        True,
        True,
        True,
        True,
        True,
        False,
        False,
    ]
    assert first.market_cap_yi.isna().iloc[[1, 3, 4, 7]].all()
    assert second.turnover_rate.iloc[1] == 2
    assert first["turnover_mean_pct.3"].isna().all()
    assert first["turnover_sum_pct.3"].isna().all()
    condition = StudyCondition(field="turnover_sum_pct", operator="lte", value=100, window=3)
    hit, known = study.evaluate_condition(condition, first, bounds)
    assert not hit.any() and not known.any()


def test_non_market_fields_never_touch_metrics(days, monkeypatch):
    monkeypatch.setattr(
        metrics, "exact_market_metrics", lambda *_a, **_k: pytest.fail("unexpected metrics")
    )
    raw = {"000001": _bars(days)}.get
    assert study.with_market_metrics(raw, [("volume_ratio", 5)], days) is raw
    study.sync_market_metrics([("change_pct", None)], days, [days[-1]])
    with pytest.raises(ValueError, match="交易日历"):
        study.sync_market_metrics(FIELDS, days[:-1], [days[-1]])


def test_sync_deduplicates_ranges_and_rejects_stale_source_before_write(days, monkeypatch):
    calls = []

    def fetch(td):
        calls.append(td)
        return pd.DataFrame(
            {
                "symbol": ["000001"],
                "trade_date": [td],
                "total_mv": [2500000],
                "turnover_rate": [2],
            }
        ), "synthetic"

    cached = _write(days[1])
    before = cached.read_bytes()
    monkeypatch.setattr(metrics, "default_metrics_chain", lambda: SimpleNamespace(fetch=fetch))
    points = [days[2], days[-1], days[-2]]
    study.sync_market_metrics(FIELDS, days, points)
    assert calls == [f"{day:%Y%m%d}" for day in [days[0], days[2], *days[-4:]]]
    assert cached.read_bytes() == before
    study.sync_market_metrics(FIELDS, days, points)
    assert len(calls) == 6
    invalid = _write(days[4], dates=[days[5]] * 2)
    original = invalid.read_bytes()
    monkeypatch.setattr(
        metrics,
        "default_metrics_chain",
        lambda: SimpleNamespace(fetch=lambda _td: fetch(days[3].strftime("%Y%m%d"))),
    )
    with pytest.raises(ValueError, match="交易日"):
        study.sync_market_metrics([("turnover_rate", None)], days, [days[4]])
    assert invalid.read_bytes() == original
    monkeypatch.setattr(
        metrics, "default_metrics_chain", lambda: SimpleNamespace(fetch=lambda _td: None)
    )
    with pytest.raises(ValueError, match="daily_basic"):
        study.sync_market_metrics([("turnover_rate", None)], days, [days[4]])


def test_study_replays_frozen_values_after_local_cache_changes(days, monkeypatch):
    monkeypatch.setattr(study, "resolve_study_members", lambda *_: [("000001", "样本")])
    monkeypatch.setattr(study, "resolve_market_calendar", lambda _: (days, days[-1]))
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda _: _bars(days))
    for index, day in enumerate(days):
        _write(day, rates=(index, 0))
    # 观察第五天起算的上一日刚好未命中，首次进入的判定需要多读一日的截面。
    query = StudyQuery.model_validate(
        {
            "codes": ["000001"],
            "lookback_days": 5,
            "sample_policy": "first",
            "conditions": [
                {"field": "turnover_sum_pct", "window": 3, "operator": "gte", "value": 12},
                {"field": "turnover_mean_pct", "window": 3, "operator": "gte", "value": 4},
                {"field": "market_cap_yi", "operator": "eq", "value": 250},
                {"field": "turnover_rate", "operator": "gte", "value": 0},
            ],
        }
    )
    result = study.run_study(query)
    assert result.events_total == 1 and result.events[0].event_date == days[5]
    assert result.coverage.current_matches == 1
    assert result.current_matches[0].values["turnover_sum_pct.3"] == 24
    _write(days[-1], rates=(np.nan, 0))
    _write(days[4], rates=(0, 0))
    newer = study.rerun_study(result.study_id)
    assert newer.coverage.current_missing == 1
    assert newer.diff.unavailable == ["000001"]
    monkeypatch.setattr(
        metrics, "exact_market_metrics", lambda *_a, **_k: pytest.fail("read live data")
    )
    evidence = study.study_evidence(result.run_id, "000001", days[5])
    assert [item.actual for item in evidence.conditions] == [12, 4, 250, 5]
    assert evidence.outcome == result.events[0]
    latest = study.study_evidence(result.run_id, "000001", days[-1])
    assert [item.actual for item in latest.conditions] == [24, 8, 250, 9]


def test_same_cached_dates_for_current_previous_experiment_and_chart(days, monkeypatch):
    from kan.service import experiments, trend_search

    monkeypatch.setattr(trend_search, "resolve_market_calendar", lambda _, **kwargs: (days, days[-1]))
    monkeypatch.setattr(
        trend_search, "resolve_study_members", lambda _, codes: [(s, s) for s in codes]
    )
    monkeypatch.setattr(trend_search, "_industries", lambda: {})
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda _: _bars(days))
    for i, day in enumerate(days[-4:]):
        # 第二只股票只缺前一窗口所需的首日，不能把它判成新出现。
        _write(day, rates=(i, i), dates=[day, day if i else days[0]])
    scope = {"universe": "codes", "codes": ["000001", "000002"], "compare_to": "previous_session"}
    conditions = [{"field": "turnover_sum_pct", "window": 3, "operator": "gte", "value": 5}]
    query = trend_search.TrendSearchQuery.model_validate(
        {
            **scope,
            "conditions": conditions,
            "columns": [{"field": "market_cap_yi"}],
        }
    )
    result = trend_search.search_trends(query)
    assert result.coverage.matched == 2 and result.rows[0].values["market_cap_yi"] == 250
    assert [item.status for item in result.comparison.rows] == ["entered", "uncertain"]
    previous = trend_search.trend_search_evidence(query, "000001", days[-2])
    assert previous.conditions[0].actual == 3 and previous.conditions[0].matched is False
    experiment = experiments.run_experiment(
        experiments.ExperimentRequest.model_validate(
            {
                **scope,
                "variants": [{"name": "合计", "conditions": conditions}],
            }
        )
    )
    assert experiment.variants[0].comparison == result.comparison.coverage
    assert experiment.rows[0].outcomes[0].current.conditions[0].actual == 6
    assert experiment.rows[1].outcomes[0].previous.matched is None
