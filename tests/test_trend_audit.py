"""同一份行情经过原筛选与转换后的程序，逐股对照命中、未知、日期和范围。"""
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from kan.domain.market_study import StudyColumn, StudyCondition
from kan.service import market_study, trend_search
from kan.service.programs import run_program
from kan.service.trend_audit import TrendProgramRequest, trend_program
from kan.service.trend_search import TrendSearchQuery, search_trends
from kan.service.trend_summary import summarize_trends

DAYS = pd.bdate_range("2026-01-05", periods=7).date.tolist()
PRICES = {
    "000001": [10., 10., 10., 11., 12., 13., 9.],
    "000002": [10., 10., 10., 11., 12., 11., 9.],
    "000003": [10., 10., np.nan, 11., 12., 10., 11.],
    "000004": [10., 10., 10., 11., 12., np.nan, 14.],
}


@pytest.fixture
def market(monkeypatch):
    def read(symbols, days, **kwargs):
        def frame(code):
            prices = PRICES[code]
            data = pd.DataFrame({
                "date": DAYS, "open": prices, "high": prices, "low": prices,
                "close": prices, "volume": 10., "amount": 100.,
            })
            return market_study.prepare_history(data, days, through_cutoff=True)
        return frame

    def calendar(day, **kwargs):
        return DAYS, day or DAYS[-2]

    for module in (market_study, trend_search):
        monkeypatch.setattr(module, "resolve_market_calendar", calendar)
        monkeypatch.setattr(module, "cached_history_reader", read)
    class Daily:
        def get(self, code):
            return read([code], DAYS)(code).reset_index().assign(adj_factor=1.)

    monkeypatch.setattr("kan.data.ohlc_history.CachedDailyHistory", lambda *a, **kw: Daily())
    monkeypatch.setattr(trend_search, "_industries", lambda: dict.fromkeys(PRICES, "行业甲"))
    monkeypatch.setattr(trend_search, "resolve_study_members", lambda universe, codes: [
        (code, "样本" + code) for code in (codes or PRICES)
    ])
    return TrendSearchQuery(
        universe="codes", codes=list(PRICES), boards=["main"], industries=["行业甲"], exclude_st=True,
        compare_to="previous_session", swing_reversal_pct=7.5,
        conditions=[
            StudyCondition(field="change_pct", operator="gt", value=0),
            StudyCondition(field="change_pct", operator="lte", value=10),
            StudyCondition(field="past_return_pct", window=2, secondary=1, operator="gte", value=0),
        ],
        columns=[StudyColumn(field="position", window=20)],
    )


def test_all_source_forms_retain_original_scope_and_exact_current_day_classification(market):
    raw = search_trends(market)
    summary = summarize_trends(raw)
    assert [row.symbol for row in raw.rows] == ["000001"]
    assert len(raw.missing_rows) == 2
    for source in (market, raw, summary):
        request = TrendProgramRequest.model_validate({"source": source.model_dump(mode="json")})
        program = request.to_program()
        assert program.member_selection().model_dump() == {
            "universe": "codes", "codes": list(PRICES), "boards": ["main"], "industries": ["行业甲"], "exclude_st": True,
        }
        assert program.as_of == source.as_of and program.swing_reversal_pct == 7.5
        assert program.compare_to is None and program.lookback_days == 1
        assert program.sample_policy == "every" and program.paths is None
        assert len(program.rules) == 3 and len(program.metrics) == 3
        assert program.metrics["指标2"].spec == ("past_return_pct", 2, 1)
        result = run_program(program)
        assert result.first_date == result.as_of == raw.as_of == DAYS[-2]
        assert result.coverage.missing == raw.coverage.missing
        assert result.coverage.evaluated == raw.coverage.evaluated
        assert [row.symbol for row in result.current] == summary.matched_codes
        assert result.current[0].values["指标3"] is None
    audit = run_program(trend_program(summary, mode="audit"))
    groups = audit.analysis.audit.overall
    assert groups.kept == raw.coverage.matched
    assert groups.removed == raw.coverage.evaluated - raw.coverage.matched
    # 缺行情的股票不会进基础样本，行情有效但指标缺历史的股票在条件内单列。
    assert groups.unknown == audit.coverage.missing == 1
    assert groups.unknown + audit.coverage.missing == raw.coverage.missing


def test_longer_research_keeps_the_cutoff_and_never_uses_later_prices(market):
    program = trend_program(search_trends(market), mode="audit", lookback_days=3, windows=[1, 3])
    result = run_program(program)
    assert result.as_of == DAYS[-2] and result.first_date == DAYS[-4]
    first, last = result.analysis.audit.overall.windows
    assert first.window == 1 and last.window == 3
    assert first.kept.pending == 1
    assert last.known.complete == 0


@pytest.mark.parametrize("op", ["gt", "gte", "lt", "lte", "eq"])
def test_strict_float_edges_follow_the_original_screener(market, op):
    # 恰小于最新均线的可表示数。研究表达式直接比较时相对容差会把它当作相等。
    query = TrendSearchQuery(conditions=[
        StudyCondition(field="ma_close", window=2, operator=op, value=np.nextafter(12.5, 0)),
    ])
    original = search_trends(query)
    result = run_program(trend_program(query))
    assert [row.symbol for row in result.current] == [row.symbol for row in original.rows]
    assert result.coverage.missing == original.coverage.missing


def test_large_program_and_duplicate_rules_keep_order_and_share_metric():
    thresholds = [i - 15.5 for i in range(32)]
    query = TrendSearchQuery(conditions=[
        StudyCondition(field="change_pct", operator="gte", value=n) for n in thresholds
    ])
    program = trend_program(query, mode="audit")
    assert len(program.metrics) == 1 and len(program.rules) == 32
    assert list(program.rules) == program.analysis.audit.rules
    assert trend_program(query).event == " and ".join(program.rules)
    assert TrendProgramRequest(source=query, mode="audit").to_program() == program


@pytest.mark.parametrize(("source", "error"), [
    ({}, "至少一个"),
    ({"conditions": [{"field": "previous_up_days", "operator": "gte", "value": 2}]}, "下界"),
    ({"conditions": [{"field": "change_pct", "operator": "eq", "value": 0}],
      "columns": [{"field": "up_days"}]}, "下界"),
    ({"reference": {"symbol": "000001", "as_of": DAYS[0]},
      "conditions": [{"field": "shape_distance", "window": 3, "operator": "lt", "value": 2}]}, "参照"),
    ({"conditions": [{"field": "ma_close", "window": n, "operator": "gt", "value": 1} for n in range(2, 34)],
      "columns": [{"field": "change_pct"}]}, "32"),
])
def test_unsupported_inputs_fail_before_consuming_data(source, error):
    with pytest.raises(ValueError, match=error):
        trend_program(TrendSearchQuery.model_validate(source))


def test_input_validates_before_conversion(market):
    for part in ({"mode": "other"}, {"windows": [0]}, {"lookback_days": True}, {"windows": []}):
        with pytest.raises(ValidationError):
            TrendProgramRequest.model_validate({"source": market, **part})
    counts = summarize_trends(search_trends(market), counts_only=True)
    with pytest.raises(ValidationError):
        TrendProgramRequest.model_validate({"source": counts.model_dump(mode="json")})
