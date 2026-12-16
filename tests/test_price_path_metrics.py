"""按收盘路径核对观察字段，包括时间边界、缺日与剔除单日后的复合收益。"""

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from kan.domain.market_study import StudyCondition, StudyQuery
from kan.service import market_study as study
from kan.service import trend_search as search


def bars(prices):
    return pd.DataFrame({
        "date": pd.bdate_range("2025-01-06", periods=len(prices)),
        **dict.fromkeys(("open", "close", "high", "low"), prices), "_source": "synthetic",
    })


FIELDS = ("min_segment_return_pct", "ma_bias_pct", "return_ex_top2_pct", "max_drawdown_pct")


def metrics(raw, window, *, days=None):
    frame = study.prepare_history(raw, raw.date.dt.date.tolist() if days is None else days)
    values, _ = study.calculate_metrics(frame, [(field, window) for field in FIELDS])
    return values.drop(columns=["change_pct"]).set_axis(FIELDS, axis=1)


def test_three_segments_compound_signed_loss_and_window_boundaries():
    raw = bars([100, 130, 99, 110, 114, 115, 121, 139.15, 125.235, 150.282])
    values = metrics(raw, 3)
    # 三段分别为 +10%、+10%、+24.2%。窗口末三日为 +15%、-10%、+20%。
    assert values.iloc[-1].to_list() == pytest.approx([
        10, 100 * (150.282 / np.mean([139.15, 125.235, 150.282]) - 1), -10, -10,
    ])
    assert [values[key].first_valid_index() for key in FIELDS] == list(raw.date.dt.date.iloc[[9, 2, 3, 3]])
    assert metrics(bars([100, 90, 91, 95, 100]), 3).iloc[-1].max_drawdown_pct == 0
    # 单一复权基准同比例改变不会改变这些无量纲的指标。
    scaled = raw.copy()
    scaled[["open", "close", "high", "low"]] *= .567
    pd.testing.assert_frame_equal(values, metrics(scaled, 3))
    # 三段内部缺日，即使端点齐全也不能认定趋势；缺口退出短窗口后允许计算。
    broken = metrics(raw.drop(index=1), 3, days=raw.date.dt.date.tolist())
    assert pd.isna(broken.iloc[-1].min_segment_return_pct)
    assert np.isfinite(broken.iloc[-1, 1:]).all()
    assert metrics(raw.drop(index=8), 3, days=raw.date.dt.date.tolist()).iloc[-1].isna().all()


def test_top_two_always_remove_two_and_compound_remaining_returns():
    assert metrics(bars([100, 90, 72, 36]), 3).iloc[-1].return_ex_top2_pct == pytest.approx(-50)
    assert metrics(bars([100, 150, 225, 225, 225]), 4).iloc[-1].return_ex_top2_pct == 0
    assert metrics(bars([100, 200, 100, 200, 100]), 4).iloc[-1].return_ex_top2_pct == pytest.approx(-75)
    flat = metrics(bars([15.27] * 13), 4)
    assert (flat.iloc[-1] == 0).all()
    tiny = metrics(bars([10 * (1 + 1e-10) ** j for j in range(13)]), 4)
    assert tiny.iloc[-1].return_ex_top2_pct == pytest.approx(2e-8, rel=1e-5, abs=0)


def test_required_windows_and_catalog_match_public_conditions():
    catalog = {item["field"]: item for item in study.FIELD_CATALOG}
    for name in FIELDS:
        assert catalog[name]["window"] and catalog[name]["unit"] == "%"
        with pytest.raises(ValidationError):
            StudyCondition(field=name, operator="gt", value=0)
    with pytest.raises(ValidationError, match="至少 3"):
        StudyCondition(field="return_ex_top2_pct", operator="gt", value=0, window=2)


def test_search_and_study_use_all_three_segments_and_same_compared_day(monkeypatch):
    # W=20 时，历史研究最早样本也要能回看完整 61 根，不能在研究起点重新计时。
    raw = bars(np.array([100 * 1.005 ** i for i in range(71)]))
    days = raw.date.dt.date.tolist()
    monkeypatch.setattr(search, "resolve_market_calendar", lambda as_of, **kwargs: (days, days[-1]))
    monkeypatch.setattr(search, "resolve_study_members", lambda universe, codes: [("000001", "合成公司")])
    monkeypatch.setattr(search, "_industries", lambda: {})
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda symbol: raw)
    conditions = [StudyCondition(field=field, operator="gte", value=0, window=20) for field in FIELDS]
    scope = {"universe": "codes", "codes": ["000001"], "conditions": conditions}
    query = search.TrendSearchQuery(**scope, compare_to="previous_session")
    current = search.search_trends(query)
    study_query = StudyQuery(**scope, lookback_days=10, sample_policy="every")
    result, _, _ = study.evaluate_study(study_query, [("000001", "合成公司", raw)], days, days[-1])
    assert result.coverage.evaluated_stock_days == len(result.events) == 10
    by_date = {event.event_date: event for event in result.events}
    assert sorted(by_date) == days[-10:]
    for field in FIELDS:
        key = f"{field}.20"
        assert current.rows[0].values[key] == result.current_matches[0].values[key]
    assert current.comparison.coverage.continued == 1
    previous = search.trend_search_evidence(query, "000001", at=days[-2])
    assert {item.condition.key: item.actual for item in previous.conditions} == by_date[days[-2]].values


def test_study_uses_batch_history_only_until_cutoff_and_freezes_reference(tmp_path, monkeypatch):
    from kan.data import ohlc_history as facts
    from kan.storage import paths

    days = pd.bdate_range("2025-01-06", periods=80).date.tolist()
    cutoff = days[-2]
    monkeypatch.setattr(paths, "BASE_DIR", tmp_path)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    monkeypatch.setattr(facts, "DATA_DIR", tmp_path)
    monkeypatch.setattr("kan.data.fetcher.get_cached", lambda code, **kwargs: None)
    members = [("000001", "有行情"), ("000002", "无行情")]
    for service in (study, search):
        monkeypatch.setattr(service, "resolve_market_calendar", lambda as_of=None, **kwargs: (days, as_of or days[-1]))
        monkeypatch.setattr(service, "resolve_study_members", lambda u, c: members)
    monkeypatch.setattr(search, "_industries", lambda: {})

    def write(day, close):
        # 模拟资产发生拆分，仅使用同一口径还原后才能得到正确窗口收益。
        factor = 2 if day > days[50] else 1
        quotes = [close / factor, 8.]
        pd.DataFrame({
            "ts_code": ["000001.SZ", "000003.SZ"], "trade_date": day.strftime("%Y%m%d"),
            **dict.fromkeys(("open", "high", "low", "close"), quotes), "vol": 10, "adj_factor": [factor, 1],
            "pre_close": [(99 + days.index(day)) / factor, 8.],
        }).to_parquet(facts._facts_path(day.strftime("%Y%m%d")))

    for i, day in enumerate(days):
        write(day, 100 + i)
    # 历史研究的调整基准、前置日、形态参照均应按各自的截止日取数。
    conditions = [
        StudyCondition(field="min_segment_return_pct", window=12, operator="gt", value=0),
        StudyCondition(field="shape_distance", window=3, operator="gte", value=0),
    ]
    reference = {"symbol": "000003", "as_of": days[4]}
    args = {"codes": [m[0] for m in members], "universe": "codes", "conditions": conditions,
            "as_of": cutoff, "reference": reference}
    search_result = search.search_trends(search.TrendSearchQuery(**args))
    result = study.run_study(StudyQuery(**args, lookback_days=5, sample_policy="every"))
    assert result.coverage.evaluated_stock_days == result.events_total == 5
    assert result.coverage.current_missing == 1 and result.unavailable_symbols == ["000002"]
    assert result.current_matches[0].close == search_result.rows[0].close == 89
    assert all(search_result.rows[0].values[k] == v for k, v in result.current_matches[0].values.items())
    assert [bar.date for bar in result.reference_bars] == days[2:5]
    assert result.reference_source == "tushare_market_batch"
    evidence = study.study_evidence(result.run_id, "000001", cutoff)
    assert evidence.bars[-1].date == cutoff and evidence.outcome.status == "pending"
    assert np.isclose(evidence.conditions[0].actual, (178 / 166 - 1) * 100)
    write(cutoff, 60)
    for ref_day in days[2:5]:
        facts._facts_path(ref_day.strftime("%Y%m%d")).unlink()
    rerun = study.rerun_study(result.study_id)
    assert rerun.as_of == cutoff and rerun.diff.removed == ["000001"]
    assert rerun.reference_bars == result.reference_bars
    assert study.study_evidence(result.run_id, "000001", cutoff) == evidence
