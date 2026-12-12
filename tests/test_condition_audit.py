"""用已知的股票日分组，独立核验条件贡献、观察分母和事后追溯。"""

from datetime import date

import numpy as np
import pytest
from pydantic import ValidationError

from kan.core.condition_audit import audit_conditions
from kan.core.event_samples import sample_mask
from kan.core.formulas import evaluate_program
from kan.data.historical_scope import HistoricalScope
from kan.domain.condition_audit import ConditionAudit
from kan.domain.programs import ResearchProgram
from kan.service.program_report import ProgramPanel
from kan.service.programs import program_output

DAYS = [date(2026, 12, n) for n in range(7, 12)]
CODES = [f"{n:06d}" for n in range(1, 9)]
RULES = {"收阳": "close > open", "量": "volume > 10"}


def study(*, active=None, **changes):
    # 首日依次为：全过、只缺量、只缺收阳、都否、真未知、假未知、未知真、未知假。
    close = np.full((len(CODES), len(DAYS)), 10.0)
    close[:, 1] = [11, 9, 11, 12, 8, 10, 11, 8]
    close[0, 2] = np.nan
    opening = close.copy()
    opening[:, 0] = [9, 9, 11, 11, 9, 11, np.nan, np.nan]
    volume = np.full_like(close, 11.0)
    volume[:, 0] = [12, 8, 12, 8, np.nan, np.nan, 12, 8]
    data = {"open": opening, "close": close, "volume": volume, "low": close - 2, "high": close + 2}
    query = ResearchProgram.model_validate({
        "rules": RULES, "event": "close > 0", "lookback_days": len(DAYS), "sample_policy": "every",
        "analysis": {"sample_dates": [DAYS[0]]}, "paths": {"windows": [1, 2, 5]}, **changes,
    })
    plan = query.compiled_trials()[0][1]
    industries = ["行业"] * len(CODES)
    values, matches, counts = evaluate_program(plan, data, industries, index=None, active=active)
    history = None
    if active is not None:
        history = HistoricalScope(
            codes=CODES, active=active, names=np.full_like(close, "旧名", dtype=object),
            industries=np.full_like(close, "旧业", dtype=object), excluded_st=0, warnings=[],
        )
    return ProgramPanel(
        program=query, members=[(code, "现名") for code in CODES], industries=industries, points=DAYS,
        values=values, counts=counts, eligible=sample_mask(query, DAYS), index=None, excluded=0, history=history,
        booleans={k for k, v in plan.rules.items() if v.boolean},
    ), matches


def counts(sample):
    return sample.total, sample.kept, sample.removed, sample.unknown


def test_program_audit_slices_share_coverage_and_keep_case_evidence_opt_in():
    panel, matches = study(analysis={
        "only": True, "sample_dates": [DAYS[0]],
        "audit": {"rules": list(RULES), "detail": "marginal", "pairs": True,
                  "trace": {"rule": "量", "mode": "marginal", "status": "removed", "window": 1}},
    })
    result = panel.report(matches, [], None)
    audit = result.analysis.audit
    assert result.events == result.summaries == []
    assert result.coverage.events == audit.overall.total == 8
    assert audit.rules[1].marginal.windows[0].positive_delta_pp == 50
    assert audit.rules[1].standalone.windows == audit.rules[1].funnel.windows == []
    stats = program_output(result, report="audit")
    cases = program_output(result, report="trace")
    assert stats["coverage"] == cases["coverage"]
    assert not {"current", "events", "matched_codes", "program", "scope_codes"}.intersection(stats)
    case, = cases["analysis"]["audit"]["trace"]["rows"]
    assert case["symbol"] == "000002" and case["windows"][0]["return_pct"] == -10
    assert set(cases["analysis"]["audit"]) == {"trace"}
    assert set(stats["analysis"]["audit"]) == {"overall", "rules", "pairs"}
    assert program_output(result, counts_only=True)["analysis"]["audit"] == stats["analysis"]["audit"]
    with pytest.raises(ValueError, match="仅计数"):
        program_output(result, report="trace", counts_only=True)


def test_audit_partitions_conditions_and_measures_lift_against_comparable_baseline():
    result = audit_conditions(*study(), ConditionAudit(rules=list(RULES), pairs=True))
    assert counts(result.overall) == (8, 1, 3, 4)
    a, b = result.rules
    assert counts(a.standalone) == counts(b.standalone) == (8, 3, 3, 2)
    assert a.funnel == a.standalone
    assert counts(b.funnel) == counts(a.marginal) == counts(b.marginal) == (3, 1, 1, 1)
    # 同一保留组，在不同对照池上的边际变化也不同。
    assert a.marginal.windows[0].positive_delta_pp == 0
    assert b.marginal.windows[0].positive_delta_pp == 50
    first, second, last = result.overall.windows
    assert first.window == 1
    assert first.known.complete == 4 and first.known.positive == 3
    assert first.kept.positive_ratio_pct == 100
    assert first.removed.complete == 3 and first.removed.positive == 2
    assert first.positive_delta_pp == 25
    assert first.mean_delta_pp == pytest.approx(2.5)
    assert first.median_delta_pp == pytest.approx(0)
    assert first.unknown.complete == 4
    assert (second.kept.missing, second.kept.complete) == (1, 0)
    assert second.known.complete == 3
    assert second.positive_delta_pp is second.mean_delta_pp is second.median_delta_pp is None
    assert (last.known.pending, last.known.missing, last.known.complete) == (3, 1, 0)
    assert (last.unknown.pending, last.unknown.missing) == (4, 0)
    pair, = result.pairs
    assert pair.left == "收阳" and pair.right == "量"
    assert (pair.known, pair.unknown, pair.both_kept, pair.both_removed) == (4, 4, 1, 1)
    assert pair.only_left_removed == pair.only_right_removed == 1
    assert pair.overlap_pct == pytest.approx(100 / 3)
    assert result.trace is None


def test_rule_order_only_changes_funnel_and_unknown_does_not_count_as_a_near_miss():
    original = audit_conditions(*study(), ConditionAudit(rules=list(RULES)))
    reverse = audit_conditions(*study(), ConditionAudit(
        rules=["量", "收阳"], trace={"mode": "marginal", "rule": "收阳", "status": "removed"},
    ))
    assert original.overall == reverse.overall
    assert original.rules[0].marginal == reverse.rules[1].marginal
    assert original.rules[0].funnel.total == 8
    assert reverse.rules[1].funnel.total == 3
    row, = reverse.trace.rows
    assert row.symbol == CODES[2] and row.failed == ["收阳"] and row.unknown == []
    assert row.values["收阳"] is False and row.values["open"] == 11
    assert row.windows[0].return_pct == 10


@pytest.mark.parametrize(("outcome", "window", "expected"), [
    ("negative", 1, [2, 5, 8]), ("positive", 1, [1, 3, 4, 7]), ("flat", 1, [6]),
    ("pending", 5, list(range(2, 9))), ("missing", 5, [1]),
])
def test_trace_of_later_outcome_never_filters_statistics(outcome, window, expected):
    result = audit_conditions(*study(), ConditionAudit(
        rules=list(RULES), detail="counts", trace={"window": window, "outcome": outcome},
    ))
    assert counts(result.overall) == (8, 1, 3, 4)
    assert result.rules[0].standalone.windows == []
    assert result.rules[1].marginal.windows == []
    assert [r.symbol for r in result.trace.rows] == [CODES[i - 1] for i in expected]
    assert all(len(r.windows) == 1 and r.windows[0].window == window for r in result.trace.rows)


def test_trace_keeps_scope_sampling_and_filter_failures_separate():
    active = np.ones((8, 5), dtype=bool)
    active[1, 0] = False
    args = study(active=active)
    trace = {"codes": ["sz000001", CODES[0], CODES[1], CODES[2], CODES[4], "999999"],
             "dates": DAYS[:2], "rule": "量", "mode": "funnel"}
    result = audit_conditions(*args, ConditionAudit(rules=list(RULES), trace=trace))
    assert result.overall.total == 7
    assert result.trace.total == 10
    first, out, skipped, missing, absent = result.trace.rows[5:]
    assert first.name == "旧名" and first.industry == "旧业" and first.status == "kept"
    assert out.status == absent.status == "unselected"
    assert not out.in_scope and not absent.in_scope
    assert out.values == {} and out.matched is None and not out.windows
    assert skipped.status == "unreached" and skipped.sampled and skipped.failed == ["收阳"]
    assert missing.status == "unknown" and missing.unknown == ["量"]
    assert not result.trace.rows[0].eligible and result.trace.rows[0].matched
    assert not result.trace.rows[0].sampled and "日期" in result.trace.rows[0].reason
    filtered = audit_conditions(*args, ConditionAudit(rules=list(RULES), trace={
        **trace, "status": "unselected", "offset": 1, "limit": 2,
    }))
    assert filtered.trace.total == 7 and filtered.trace.truncated
    assert filtered.trace.rows == result.trace.rows[1:3]


def test_initial_sampling_is_never_repeated_after_applying_a_rule():
    args = study(sample_policy="first", analysis=None, event="close > 10")
    result = audit_conditions(*args, ConditionAudit(
        rules=["量"], trace={"codes": [CODES[0], CODES[1]], "dates": DAYS[:3]},
    ))
    assert result.overall.total == 4
    rows = result.trace.rows
    assert not rows[0].sampled and rows[0].matched is None
    assert "基础事件未知" in rows[0].reason
    assert rows[2].sampled and rows[2].status == "kept"
    assert rows[3].matched is False and rows[3].status == "unselected"
    policy = audit_conditions(*study(sample_policy="first", analysis=None), ConditionAudit(
        rules=["量"], trace={"codes": [CODES[0]], "dates": DAYS[:2]},
    ))
    assert "已经满足" in policy.trace.rows[0].reason and "无法判断" in policy.trace.rows[1].reason
    blocked = audit_conditions(*study(sample_policy="non_overlapping", analysis=None), ConditionAudit(
        rules=["量"], trace={"codes": [CODES[0]], "dates": [DAYS[1]]},
    ))
    assert "不重叠窗口" in blocked.trace.rows[0].reason


def test_no_paths_and_duplicate_effects_need_no_guessed_ratios():
    rules = {f"规则{k}": "close > 0" for k in range(32)}
    result = audit_conditions(*study(paths=None, rules=rules), ConditionAudit(
        rules=list(rules), pairs=True, trace={"limit": 1},
    ))
    assert result.overall.windows == [] and result.trace.rows[0].windows == []
    assert len(result.rules) == 32 and len(result.pairs) == 496
    assert all(pair.overlap_pct is None for pair in result.pairs)
    assert all(row.marginal.removed == 0 for row in result.rules)
    empty = audit_conditions(*study(event="close < 0"), ConditionAudit(rules=list(RULES), pairs=True, trace={}))
    assert empty.overall.total == empty.trace.total == 0
    assert empty.overall.windows[0].known.positive_ratio_pct is None


@pytest.mark.parametrize("changes", [
    {"rules": []}, {"rules": ["量", "量"]}, {"rules": ["不存在"]}, {"rules": ["金额"]},
    {"trace": {"rule": "未声明"}}, {"trace": {"window": 4}}, {"trace": {"outcome": "positive"}},
    {"trace": {"dates": ["2026-12-06"]}}, {"trace": {"mode": "marginal"}},
    {"trace": {"status": "unselected"}}, {"trace": {"codes": ["123"]}}, {"trace": {"limit": 0}},
    {"trace": {"codes": ["000001"], "status": "unselected", "outcome": "pending", "window": 1}},
])
def test_reject_ambiguous_inputs(changes):
    program = ResearchProgram(event="close > 0", rules={**RULES, "金额": "close * volume"}, paths={"windows": [1]})
    with pytest.raises((ValueError, ValidationError)):
        options = ConditionAudit.model_validate({"rules": list(RULES), **changes})
        options.check(program.compiled_trials()[0][1], program.paths)
        options.check_dates(DAYS)
