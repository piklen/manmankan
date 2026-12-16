"""多组对照共用一份行情，和逐组独立筛选对照。"""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from kan.api import ExperimentRequest, run_experiment
from kan.service import trend_search as trend
from kan.web.app import create_app
from kan.web.security import SESSION_HEADER_NAME

UP = {"field": "up_days", "operator": "gte", "value": 2}
RISING = {"field": "change_pct", "operator": "gt", "value": 0}
RETURN = {"field": "return_pct", "window": 2, "operator": "gt", "value": 0}
GROUPS = [{"name": "连续", "conditions": [UP, RISING]}, {"name": "区间", "conditions": [RETURN]}]


@pytest.fixture
def market(monkeypatch):
    days = pd.bdate_range("2026-01-05", periods=5).date.tolist()
    prices = {
        "000001": [10, 12, 9, 10, 11],  # 两组新出现
        "000002": [12, 11, 10, 9, 10],  # 第一组差一项
        "000003": [10, 12, 13, 14, 12],  # 两组退出
        "000004": [15, 14, 13, 12, 11],  # 两组都不符，明细省略
        "000005": [10, 9, 8, 9],  # 当日缺失
        "000006": [],  # 无资料
        "000007": [10, 11, 12, 13, 14],  # 至少四日
        "000008": [10, 12, 14, 9, 15],  # 只命中第二组，第一组差一项
    }
    calls = []

    def cached(symbol):
        calls.append(symbol)
        series = prices[symbol]
        if not series:
            return None
        return pd.DataFrame(
            {
                "date": days[: len(series)],
                "open": series,
                "high": series,
                "low": series,
                "close": series,
                "volume": 1000,
            }
        )

    monkeypatch.setattr("kan.data.fetcher.get_cached", cached)
    monkeypatch.setattr(trend, "_industries", lambda: dict.fromkeys(prices, "行业甲"))
    monkeypatch.setattr(trend, "resolve_market_calendar", lambda day, **kwargs: (days, day or days[-1]))
    monkeypatch.setattr(
        trend,
        "resolve_study_members",
        lambda scope, codes: [(code, f"名称{code}") for code in (codes or prices)],
    )
    return days, calls


def test_overlap_near_miss_missing_and_changes_match_independent_searches(market, monkeypatch):
    days, calls = market
    request = ExperimentRequest.model_validate(
        {"variants": GROUPS, "compare_to": "previous_session"}
    )
    fields = []
    calculate = trend.calculate_metrics

    def measure(frame, items, **kwargs):
        fields.append(items)
        return calculate(frame, items, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(trend, "calculate_metrics", measure)
        result = run_experiment(request)
    assert calls == result.scope_codes and len(calls) == 8
    assert len(fields) == 7
    assert result.compared_at == days[-2]
    assert result.common_data_date == result.as_of == days[-1] and result.common_data_count == 6
    assert result.union_codes == ["000001", "000007", "000008"]
    assert result.intersection_codes == ["000001", "000007"]
    assert [group.near_miss for group in result.variants] == [2, 0]
    rows = {row.symbol: row.outcomes for row in result.rows}
    assert set(rows) == set(result.scope_codes) - {"000004"}
    assert [item.status for item in rows["000003"]] == ["exited", "exited"]
    assert rows["000002"][0].near_miss and not rows["000002"][1].near_miss
    assert [check.matched for check in rows["000002"][0].current.conditions] == [False, True]
    assert rows["000005"][0].status == "uncertain"
    assert rows["000005"][0].current.matched is None
    assert rows["000005"][0].previous.close == 9
    assert rows["000006"][1].current.reason and not rows["000006"][1].near_miss
    for i, group in enumerate(request.variants):
        baseline = trend.search_trends(
            trend.TrendSearchQuery(
                compare_to=days[-2],
                conditions=group.conditions,
            )
        )
        actual = result.variants[i]
        assert actual.coverage == baseline.coverage
        assert actual.comparison == baseline.comparison.coverage
        assert [key for key, outcomes in rows.items() if outcomes[i].current.matched] == [
            item.symbol for item in baseline.rows
        ]
        for item in baseline.comparison.rows:
            outcome = rows[item.symbol][i]
            assert (outcome.previous, outcome.current, outcome.status) == (
                item.previous,
                item.current,
                item.status,
            )


def test_bound_and_same_metric_different_thresholds(market, monkeypatch):
    _, calls = market
    counts = []
    evaluate = trend.evaluate_values

    def evaluate_once(condition, *args):
        assert len(args[0]) == 1  # 只判断请求的截止日
        counts.append(condition.key)
        return evaluate(condition, *args)

    monkeypatch.setattr(trend, "evaluate_values", evaluate_once)
    result = run_experiment(
        ExperimentRequest.model_validate(
            {
                "universe": "codes",
                "codes": ["000007", "000007"],
                "variants": [
                    {"name": "至少", "conditions": [UP]},
                    {"name": "恰好", "conditions": [UP, {**UP, "operator": "eq", "value": 4}]},
                    {"name": "长窗口", "conditions": [RETURN, {**RETURN, "window": 10}]},
                ],
            }
        )
    )
    assert calls == ["000007"]
    assert counts == ["up_days", "up_days", "return_pct.2", "return_pct.10"]
    assert result.compared_at is None and result.variants[0].comparison is None
    outcomes = result.rows[0].outcomes
    assert [item.current.matched for item in outcomes] == [True, None, None]
    assert result.union_codes == calls and result.intersection_codes == []
    assert not any(item.near_miss or item.status or item.previous for item in outcomes)
    last = outcomes[1].current.conditions[1]
    assert last.bound == "at_least" and last.actual == 4 and last.matched is None
    assert outcomes[2].current.conditions[1].actual is None


def test_same_industry_st_and_unavailable_names(market, monkeypatch):
    _, calls = market
    monkeypatch.setattr(
        trend, "_industries", lambda: {"000001": "甲", "000002": "甲", "000003": "甲"}
    )
    monkeypatch.setattr(
        trend,
        "resolve_study_members",
        lambda scope, codes: (
            [(code, "个人名称") for code in codes]
            if scope == "codes"
            else [("000001", "样例"), ("000002", "*ST样例")]
        ),
    )
    result = run_experiment(
        ExperimentRequest.model_validate(
            {
                "universe": "codes",
                "codes": ["000001", "000002", "000003", "000004"],
                "industries": ["甲"],
                "exclude_st": True,
                "variants": GROUPS,
            }
        )
    )
    assert result.scope_codes == ["000001", "000003"] and calls == ["000001"]
    assert result.excluded_st == 1
    assert result.variants[0].coverage.missing == result.variants[0].coverage.excluded_st == 1
    assert "上市简称" in result.rows[1].outcomes[0].current.reason


@pytest.mark.parametrize(
    "variants",
    [
        [],
        [{"name": "", "conditions": [UP]}],
        [{"name": "  ", "conditions": [UP]}],
        [{"name": "空", "conditions": []}],
        [GROUPS[0], {**GROUPS[0], "name": " 连续 "}],
        [{"name": str(i), "conditions": [UP]} for i in range(9)],
        [{"name": "过多", "conditions": [UP] * 33}],
        [{"name": "参照", "conditions": [{**RETURN, "field": "shape_distance"}]}],
    ],
)
def test_variant_contract(variants):
    with pytest.raises(ValueError):
        ExperimentRequest.model_validate({"variants": variants})


def test_web_prefill_is_session_scoped_and_post_does_not_change_it(market):
    days, calls = market
    query = ExperimentRequest.model_validate({"variants": GROUPS, "as_of": days[-1]})
    client = TestClient(
        create_app(session_token="one", experiment=query, recover_jobs=False),
        base_url="http://127.0.0.1",
    )
    headers = {SESSION_HEADER_NAME: "one", "X-Kan-Web": "1"}
    path = "/api/v1/experiments"
    assert client.get(f"{path}/prefill").status_code == 401
    assert client.get(f"{path}/prefill", headers=headers).json() == query.model_dump(mode="json")
    other = TestClient(
        create_app(session_required=False, recover_jobs=False), base_url="http://127.0.0.1"
    )
    assert other.get(f"{path}/prefill").json() is None
    assert client.post(path, headers=headers, json={"variants": []}).status_code == 422
    assert (
        client.post(
            path,
            headers=headers,
            json={
                "variants": GROUPS,
                "compare_to": days[-1].isoformat(),
            },
        ).status_code
        == 400
    )
    assert not calls
    response = client.post(path, headers=headers, json={"variants": GROUPS[:1]})
    assert response.status_code == 200 and response.json()["union_codes"] == ["000001", "000007"]
    assert response.json()["intersection_codes"] == response.json()["union_codes"]
    assert {row["symbol"] for row in response.json()["rows"]} == {
        "000001",
        "000002",
        "000005",
        "000006",
        "000007",
        "000008",
    }
    assert client.get(f"{path}/prefill", headers=headers).json() == query.model_dump(mode="json")


def test_web_import_validates_without_running_or_saving(monkeypatch):
    def unexpected_access(*args, **kwargs):
        pytest.fail("import must not execute an experiment or access market/workspace data")

    monkeypatch.setattr("kan.web.api_v1.run_experiment", unexpected_access)
    monkeypatch.setattr(trend, "resolve_market_calendar", unexpected_access)
    monkeypatch.setattr(trend, "cached_history_reader", unexpected_access)
    monkeypatch.setattr("kan.storage.workspace_db._connect", unexpected_access)
    client = TestClient(
        create_app(session_token="import-test", recover_jobs=False),
        base_url="http://127.0.0.1",
        headers={SESSION_HEADER_NAME: "import-test", "X-Kan-Web": "1"},
    )
    path = "/api/v1/experiments/validate"
    raw = {
        "universe": "codes",
        "codes": ["sz000001", "000001"],
        "industries": [" 银行 ", "银行"],
        "variants": [{"name": "  甲  ", "conditions": [UP]}],
    }
    response = client.post(path, json=raw)
    assert response.status_code == 200
    normalized = response.json()
    assert normalized["codes"] == ["000001"]
    assert normalized["industries"] == ["银行"]
    assert normalized["variants"][0]["name"] == "甲"
    assert normalized["exclude_st"] is False
    assert client.post(path, json={**raw, "variants": []}).status_code == 422
    assert client.get("/api/v1/experiments/prefill").json() is None
