"""逐股历史版本、单季口径、事件可见性与离线入口。"""
from __future__ import annotations

import json
from datetime import date
from unittest.mock import Mock

import pandas as pd
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from kan.cli.dossier_cmds import app
from kan.data import financial_statements, fundamentals
from kan.data.provider_contracts import FetchFailure, FetchFailureKind
from kan.domain.dossier import DossierRequest
from kan.domain.research import ResearchDimension
from kan.service.dossier import run_dossier

CODE = "000001"
EVENT = {
    "symbol": CODE, "date": "2024-07-02", "disclosed_on": "2024-07-03", "kind": "记录",
    "title": "示例事项", "source": "自带资料",
}


def _request(**kwargs):
    return DossierRequest.model_validate({"codes": [CODE], "as_of": "2024-09-01", **kwargs})


@pytest.fixture()
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(fundamentals, "DATA_DIR", tmp_path)
    monkeypatch.setattr(financial_statements, "DATA_DIR", tmp_path)
    for module, attr in [(fundamentals, "fetch_fundamentals"), (financial_statements, "fetch_financial_statements")]:
        monkeypatch.setattr(module, attr, Mock(side_effect=AssertionError("默认只读本机")))

    def write(source, *rows):
        if source == "fina_indicator":
            pd.DataFrame(rows).to_parquet(fundamentals._cache_path(CODE))
        else:
            items = [{"ts_code": CODE + ".SZ", "report_type": "1", **row} for row in rows]
            pd.DataFrame(items).to_parquet(tmp_path / f"statement_{source}_{CODE}.parquet")

    return write


@pytest.mark.parametrize("kwargs", [
    {"codes": []}, {"codes": ["000001.SZ"]}, {"codes": ["１２３４５６"]},
    {"codes": [f"{i:06d}" for i in range(21)]}, {"as_of": "9999-12-31"},
    {"fields": []}, {"fields": ["unknown"]}, {"quarters": True}, {"quarters": 21},
    {"events": [dict(EVENT, source=" ")]}, {"events": [dict(EVENT, symbol="000002")]},
    {"events": [EVENT], "fields": [], "view": "latest"}, {"timeline_limit": 0},
])
def test_invalid_request(kwargs):
    with pytest.raises(ValidationError):
        _request(**kwargs)


def _row(period, disclosed, **values):
    return {"end_date": period, "ann_date": disclosed, **values}


def test_disclosure_cutoff_no_future_counts_or_current_period_backfill(cache):
    early = _row("20240331", "20240410", revenue=10, f_ann_date="20240411")
    updated = _row("20240331", "20240412", revenue=13)
    latest = _row("20240630", "20240812", revenue=36)
    cache("income", early, updated, latest)
    baseline = run_dossier(_request(fields=["revenue"]))
    cache(
        "income", early, updated, latest,
        _row("20240630", "20240831", f_ann_date="20240901", revenue=123),
        _row("20240630", "20240902", f_ann_date="20240831", revenue=123),
        _row("20240630", None, revenue=123),
        _row("20240630", "20240820", f_ann_date="2024", revenue=123),
        _row("20240630", "20240830", report_type="2", revenue=123),
        _row("20240630", "20240830", ts_code="000002.SZ", revenue=123),
        _row("20240630", "20240601", revenue=123),
        _row("20240629", "20240830", revenue=123),
    )
    assert run_dossier(_request(fields=["revenue"])) == baseline
    subject = baseline.subjects[0]
    assert subject.timeline_total == 3 and subject.timeline[1].redisclosed == ["income"]
    assert subject.sources["income"].periods == 2
    assert subject.periods[0].values["revenue"] == 36
    assert subject.periods[0].quarter == {"revenue": 23}
    assert subject.periods[0].quarter_delta == {"revenue": 10}
    assert subject.periods[1].disclosed_on == {"income": date(2024, 4, 12)}
    on_date = run_dossier(_request(fields=["revenue"], as_of="2024-04-11"))
    assert not on_date.ok and on_date.subjects[0].sources["income"].status == "no_visible_rows"
    next_day = run_dossier(_request(fields=["revenue"], as_of="2024-04-12"))
    assert next_day.subjects[0].periods[0].values == {"revenue": 10}


def test_differentiate_flows_balances_and_reported_ratios_across_year_boundary(cache):
    cache("income",
          _row("20230331", "20230425", revenue=10.1),
          _row("20230930", "20231025", revenue=43.2),
          _row("20231231", "20240409", revenue=67.6),
          _row("20240331", "20240425", revenue=31.5))
    cache("cashflow",
          _row("20240331", "20240425", n_cashflow_act=-2.4, c_cash_equ_beg_period=6, c_cash_equ_end_period=1))
    cache("balancesheet",
          _row("20231231", "20240409", total_assets=25),
          _row("20240331", "20240425", total_assets=24))
    cache("fina_indicator",
          _row("20230331", "20230425", roe=2.7), _row("20240331", "20240425", roe=0))
    report = run_dossier(_request(
        fields=["revenue", "roe", "n_cashflow_act", "c_cash_equ_beg_period", "c_cash_equ_end_period", "total_assets"],
        quarters=5,
    ))
    subject = report.subjects[0]
    q1, year, q3, q2, previous = subject.periods
    assert q1.period == date(2024, 3, 31) and q1.missing == []
    assert q1.quarter == {"revenue": 31.5, "n_cashflow_act": -2.4}
    assert q1.yoy_delta == {"revenue": 21.4, "roe": -2.7}
    assert q1.quarter_yoy_delta == {"revenue": 21.4}
    assert q1.quarter_delta == {"revenue": 7.1, "total_assets": -1}
    assert year.quarter == {"revenue": 24.4}
    assert q3.quarter == {} and not q2.values and previous.values["roe"] == 2.7
    assert subject.timeline[0].sources == ["balancesheet", "cashflow", "fina_indicator", "income"]
    assert report.fields["c_cash_equ_beg_period"].basis == "period_begin"
    assert report.fields["n_cashflow_act"].unit == "元"


def test_conflicting_revisions_only_remove_ambiguous_fields_and_keep_missing_sources(cache):
    cache("income",
          _row("20240630", "20240811", revenue=11, n_income_attr_p=2),
          _row("20240630", "20240812", revenue=11, n_income_attr_p=-3, update_flag="0"),
          _row("20240630", "20240812", revenue=12, n_income_attr_p=-3, update_flag="1"))
    cache("fina_indicator", _row("20240331", "20240425", roe=7))
    cache("cashflow", _row("20240630", "20240812", n_cashflow_act=float("inf")))
    cache("balancesheet", {"wrong": 42})
    report = run_dossier(_request(codes=[CODE, "000002", CODE], view="latest"))
    assert report.ok and len(report.subjects) == 2
    first, other = report.subjects
    assert first.timeline is None and len(first.periods) == 1
    period = first.periods[0]
    assert period.conflicts == ["revenue"]
    assert period.missing == ["revenue", "n_cashflow_act", "total_assets", "roe"]
    assert period.values == {"n_income_attr_p": -3}
    assert first.sources["balancesheet"].status == "invalid_cache"
    assert first.sources["fina_indicator"].latest_period == date(2024, 3, 31)
    assert other.sources["income"].status == "missing_cache" and other.periods == []


def test_user_events_never_change_facts_and_timeline_is_limited_after_cutoff(cache):
    cache("income", _row("20240630", "20240812", revenue=11))
    request = _request(view="timeline", fields=["revenue"], timeline_limit=2, events=[
        EVENT, dict(EVENT, title="之后", date="2024-09-01"),
        dict(EVENT, title="当日", disclosed_on="2024-09-01"),
        dict(EVENT, title="较晚披露", disclosed_on="2024-08-30"),
    ])
    report = run_dossier(request)
    subject = report.subjects[0]
    assert report.ok and subject.periods is None
    assert subject.timeline_total == 3 and len(subject.timeline) == 2
    assert subject.timeline[0].origin == "user" and subject.timeline[0].title == "较晚披露"
    assert subject.timeline[1].origin == "financial"
    assert "之后" not in report.model_dump_json() and "当日" not in report.model_dump_json()


def test_sync_requests_only_required_sources_and_does_not_reuse_failed_cache(cache, monkeypatch):
    cache("income", _row("20240630", "20240812", revenue=11))
    statement = Mock(return_value=({}, {(CODE, ResearchDimension.INCOME): FetchFailure(FetchFailureKind.TIMEOUT)}))
    monkeypatch.setattr(financial_statements, "fetch_financial_statements", statement)
    request = _request(fields=["revenue", "revenue"])
    report = run_dossier(request, sync=True)
    statement.assert_called_once_with([CODE], dimensions={ResearchDimension.INCOME})
    subject = report.subjects[0]
    assert not report.ok and not subject.periods
    assert subject.sources["income"].status == "sync_failed" and subject.sources["income"].failure == "timeout"


def test_cli_full_and_events_from_stdin_match_service_and_redact_invalid_input(cache):
    runner = CliRunner()
    args = ["dossier", CODE, "--as-of", "2024-09-01", "--format", "json"]
    cache("income", _row("20240630", "20240812", revenue=0))
    result = runner.invoke(app, [*args, "--fields", "revenue"])
    expected = run_dossier(_request(fields=["revenue"]))
    assert result.exit_code == 0 and json.loads(result.stdout) == expected.model_dump(mode="json", exclude_none=True)
    args.extend(["--events", "-", "--fields", "none"])
    result = runner.invoke(app, args, input=json.dumps([EVENT]))
    assert result.exit_code == 0 and json.loads(result.stdout)["subjects"][0]["timeline"][0]["title"] == EVENT["title"]
    invalid = runner.invoke(app, args, input=json.dumps([dict(EVENT, source="", title="private-data")]))
    assert invalid.exit_code == 2 and "private-data" not in invalid.stdout
    assert json.loads(invalid.stdout)["ok"] is False
