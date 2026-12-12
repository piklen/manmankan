"""多批原池的对照、重叠、同日等权、缺口和精简投影。"""

import json
from copy import deepcopy
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from kan.api import (
    CohortRequest,
    CohortResult,
    CohortStats,
    CohortSummary,
    cohort_output,
    run_cohorts,
)
from kan.cli import app
from kan.mcp import server
from kan.service import market_study as study

DAYS = [date(2026, 12, d) for d in (4, 7, 8, 9, 10, 11)]
A, B, C, D, E = [str(i).zfill(6) for i in range(1, 6)]
FIRST = {
    "date": DAYS[0], "pool": [A, B, C, D],
    "groups": {
        "甲": {
            "codes": [A, B], "reason": "原始记录甲", "counterevidence": "反证甲",
            "evidence": {A: {"reason": "成员记录"}, C: {"counterevidence": "未入组依据"}},
        },
        "乙": {"codes": [B, C]},
        "空": {"codes": []},
    },
}
MIDDLE = {"date": DAYS[3], "pool": [D, E, A], "groups": {"乙": {"codes": [E]}, "甲": {"codes": [A]}}}
LAST = {"date": DAYS[-1], "pool": [B, D], "groups": {"甲": {"codes": [B, D]}, "乙": {"codes": [D]}}}
REQUEST = {"as_of": DAYS[-1], "windows": [1, 3], "batches": [LAST, FIRST, MIDDLE]}


@pytest.fixture
def market(monkeypatch):
    prices = {
        A: [100, 110, 115, 100, 80, 100],
        B: [100, 130, 140, 120, np.nan, 100],
        C: [100, 80, np.nan, 115, 115, 115],
        D: [100] * 6,
    }
    calls = []

    def reader(codes, days):
        calls.append((codes, days))

        def read(symbol):
            calls.append(symbol)
            if symbol not in prices:
                raise study.CachedHistoryUnavailableError("缓存内没有此代码")
            frame = pd.DataFrame({
                "date": DAYS, **dict.fromkeys(("open", "high", "low", "close"), prices[symbol]),
            })
            return study.prepare_history(frame, days, through_cutoff=True)

        return read

    monkeypatch.setattr(study, "resolve_market_calendar", lambda d, **_: (DAYS, d or DAYS[-1]))
    monkeypatch.setattr(study, "cached_history_reader", reader)
    return calls


def test_original_membership_delayed_windows_and_evidence_are_preserved(market):
    result = run_cohorts(CohortRequest.model_validate(REQUEST))
    assert market == [([A, B, C, D, E], DAYS), A, B, C, D, E]
    assert [b.date for b in result.batches] == [DAYS[0], DAYS[3], DAYS[-1]]
    assert result.coverage.model_dump() == {
        "dates": 3, "observations": 9, "symbols": 5, "missing_start": 1, "ungrouped": 2, "overlapping": 2,
    }
    group = result.batches[0].groups["甲"]
    assert group.reason == "原始记录甲" and group.counterevidence == "反证甲"
    assert group.evidence[C].counterevidence == "未入组依据"
    assert group.codes == [A, B]
    assert list(result.batches[1].outcomes) == [D, E, A]
    assert result.batches[1].outcomes[E].close is None
    assert [p.missing_date for p in result.batches[1].outcomes[E].paths] == [DAYS[3], DAYS[3]]
    assert [p.status for p in result.batches[-1].outcomes[B].paths] == ["pending", "pending"]
    path = result.batches[0].outcomes[C].paths[1]
    assert path.missing_date == DAYS[2] and path.end_date is path.return_pct is None
    assert result.batches[0].outcomes[A].paths[1].max_drawdown_pct == pytest.approx(-15 * 100 / 115)
    one, three = result.pool
    assert (one.total, one.complete, one.missing, one.pending) == (9, 6, 1, 2)
    assert (three.total, three.complete, three.missing, three.pending) == (9, 3, 2, 4)
    pair = next(p for p in result.overlaps if {p.left, p.right} == {"甲", "乙"})
    assert pair.shared == 2 and pair.dates == 3
    assert {pair.left: pair.left_total, pair.right: pair.right_total} == {"甲": 5, "乙": 4}
    assert all(p.dates == 1 and p.shared == 0 for p in result.overlaps if "空" in (p.left, p.right))
    assert CohortResult.model_validate_json(result.model_dump_json()) == result


def test_equal_weight_contrasts_use_paired_dates_without_pooling_stocks(market):
    result = run_cohorts(CohortRequest.model_validate(REQUEST))
    pool = result.pool[0]
    assert pool.mean_return_pct == 0 and pool.positive_ratio_pct == pytest.approx(100 / 3)
    assert pool.equal_weight.days == 2 and pool.equal_weight.mean_pct == -2.5
    assert pool.equal_weight.full_days == 1 and pool.equal_weight.full_mean_pct == 5
    group = result.groups["甲"][0]
    assert group.mean_return_pct == pytest.approx(20 / 3)
    assert group.equal_weight.days == group.equal_weight.full_days == 2
    assert group.equal_weight.mean_pct == group.equal_weight.median_pct == 0
    assert group.equal_weight.positive_ratio_pct == 50
    assert group.vs_pool.mean_pp == 2.5 and group.vs_remainder.mean_pp == 5
    assert group.vs_remainder.days == 2 and group.vs_remainder.positive_ratio_pct == 50
    first, middle, last = (day.groups["甲"][0] for day in result.daily)
    assert first.mean_return_pct == 20 and first.remainder.mean_return_pct == -10
    assert first.vs_pool_pp == 15 and first.vs_remainder_pp == 30
    assert middle.remainder.total == 2 and middle.remainder.missing == 1
    assert last.remainder.total == 0 and last.vs_remainder_pp is last.vs_pool_pp is None
    assert result.groups["乙"][0].vs_pool.days == 1 and result.groups["乙"][0].vs_pool.mean_pp == 0
    empty = result.groups["空"][0]
    assert empty.dates == 1 and empty.total == 0 and empty.remainder.total == 4
    assert empty.mean_return_pct is empty.equal_weight.mean_pct is empty.vs_remainder.mean_pp is None


def test_sparse_batches_align_to_market_days_and_sync_only_required_dates(monkeypatch, market):
    fetched = []
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", fetched.extend)
    request = CohortRequest.model_validate({"batches": [FIRST, LAST], "windows": [1]})
    result = run_cohorts(request, sync=True)
    assert fetched == [DAYS[0], DAYS[1], DAYS[-1]] == market[0][1]
    assert result.batches[0].outcomes[A].paths[0].end_date == DAYS[1]
    assert result.batches[1].outcomes[B].paths[0].status == "pending"


def test_missing_quote_precedes_pending_and_event_day_cannot_shift(market):
    both = {**FIRST, "date": DAYS[2]}
    result = run_cohorts(CohortRequest.model_validate({
        "as_of": DAYS[4], "windows": [1, 3], "batches": [both],
    }))
    paths = result.batches[0].outcomes
    assert paths[C].close is None and paths[C].paths[1].missing_date == DAYS[2]
    assert paths[B].paths[1].missing_date == DAYS[4]
    assert paths[A].paths[1].status == "pending"
    assert (result.pool[1].complete, result.pool[1].missing, result.pool[1].pending) == (0, 2, 2)


def test_counts_and_summary_do_not_include_member_lists_or_evidence(market):
    result = run_cohorts(CohortRequest.model_validate(REQUEST))
    for model, options in (
        (CohortSummary, {"summary": True}), (CohortStats, {"summary": True, "counts_only": True}),
    ):
        output = cohort_output(result, **options)
        assert model.model_validate(output).coverage == result.coverage
        assert ("daily" in output) == (model is CohortSummary)
        assert all(word not in str(output) for word in (A, B, "原始记录甲", "反证甲", "成员记录", "batches"))
    assert cohort_output(result) == result.model_dump(mode="json")


@pytest.mark.parametrize("patch", [
    {"pool": [A, A, B, C]}, {"groups": {"组": {"codes": [A, A]}}},
    {"groups": {"甲": {"codes": [E]}}}, {"groups": {"甲": {"codes": [A], "evidence": {E: {}}}}},
    {"groups": {"  ": {"codes": []}}}, {"groups": {}}, {"pool": ["not_a_code"]},
])
def test_rejects_inconsistent_memberships(patch):
    with pytest.raises(ValidationError):
        CohortRequest.model_validate({"batches": [{**FIRST, **patch}]})


@pytest.mark.parametrize("patch", [
    {"batches": []}, {"batches": [FIRST, FIRST]}, {"windows": [1, 1]}, {"windows": [True]},
    {"windows": [121]}, {"as_of": DAYS[3]},
])
def test_rejects_invalid_dates_and_windows(patch):
    with pytest.raises(ValidationError):
        CohortRequest.model_validate({**REQUEST, **patch})


def test_non_session_rejected_before_sync(monkeypatch, market):
    fetched = []
    monkeypatch.setattr("kan.data.ohlc_history.fetch_missing_facts", fetched.extend)
    with pytest.raises(ValueError, match="市场交易日"):
        run_cohorts(CohortRequest.model_validate({"batches": [{**FIRST, "date": "2026-12-05"}]}), sync=True)
    assert not fetched and not market


def test_cli_stdin_schema_check_summary_and_private_validation(market):
    runner = CliRunner()
    schema = runner.invoke(app, ["cohorts", "--schema"])
    assert schema.exit_code == 0 and "batches" in json.loads(schema.stdout)["properties"]
    raw = json.dumps(REQUEST, default=str)
    check = runner.invoke(app, ["cohorts", "-", "--check"], input=raw)
    assert check.exit_code == 0 and json.loads(check.stdout)["observations"] == 9 and not market
    summary = runner.invoke(app, ["cohorts", "-", "--summary", "--format", "json"], input=raw)
    assert summary.exit_code == 0 and len(CohortSummary.model_validate_json(summary.stdout).daily) == 3
    bad = deepcopy(REQUEST)
    bad["batches"][1]["groups"]["甲"]["codes"].append(E)
    error = runner.invoke(app, ["cohorts", "-"], input=json.dumps(bad, default=str))
    assert error.exit_code == 2 and "当日原池" in error.stdout and "反证甲" not in error.stdout


@pytest.mark.parametrize("flags", [{}, {"summary": True}, {"counts_only": True, "summary": True}])
def test_cli_mcp_and_python_use_same_members_and_statistics(market, tmp_path, flags):
    request = CohortRequest.model_validate(REQUEST)
    expected = cohort_output(run_cohorts(request), **flags)
    source = tmp_path / "batches.json"
    source.write_text(request.model_dump_json(), encoding="utf-8-sig")
    args = ["cohorts", str(source), *("--" + name.replace("_", "-") for name in flags)]
    cli = CliRunner().invoke(app, args)
    assert cli.exit_code == 0 and json.loads(cli.stdout) == expected
    response = server._handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "kan_cohorts", "arguments": {**request.model_dump(mode="json"), **flags},
        },
    })
    assert response["result"]["structuredContent"] == expected


def test_mcp_only_takes_explicit_batches_without_local_paths_or_coerced_sync(market):
    schema = server.TOOLS["kan_cohorts"].input_schema
    assert "batches" in schema["properties"] and "file" not in schema["properties"]
    payload = CohortRequest.model_validate(REQUEST).model_dump(mode="json")
    for patch in ({"file": "path.json"}, {"sync": "false"}, {"summary": 1}):
        response = server._handle_request({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "kan_cohorts", "arguments": {**payload, **patch},
            },
        })
        assert "error" in response
    assert not market
