"""同一 JSON 经命令行、MCP 和本机网页复现多组对照。"""

import json
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from kan.cli import app
from kan.mcp import server as mcp
from kan.service import experiments, trend_search
from kan.service.market_study import prepare_history
from kan.web.app import create_app
from kan.web.security import SESSION_HEADER_NAME, SESSION_QUERY_NAME

REQUEST = {
    "universe": "codes",
    "codes": ["000001", "000002", "000003"],
    "compare_to": "previous_session",
    "variants": [
        {
            "name": "甲",
            "conditions": [{"field": "return_pct", "operator": "gt", "value": 0, "window": 2}],
        },
        {
            "name": "乙",
            "conditions": [
                {"field": "return_pct", "operator": "lt", "value": 0, "window": 2},
                {"field": "change_pct", "operator": "gt", "value": 0},
            ],
        },
    ],
}


def test_experiment_file_stdin_http_and_mcp_share_results(monkeypatch, tmp_path):
    days = pd.bdate_range("2026-01-05", periods=4).date.tolist()

    def history(prices):
        return prepare_history(pd.DataFrame({
            "date": days[:len(prices)],
            "open": prices,
            "close": prices,
            "high": prices,
            "low": prices,
        }), days)

    frames = {
        "000001": history([9, 10, 11, 12]),
        "000002": history([10, 11, 8, 9]),
        "000003": history([11, 10, 9]),
    }
    monkeypatch.setattr(trend_search, "resolve_market_calendar", lambda _: (days, days[-1]))
    monkeypatch.setattr(trend_search, "_industries", lambda: {})
    monkeypatch.setattr(trend_search, "cached_history_reader", lambda *a, **kw: frames.__getitem__)
    client = TestClient(
        create_app(session_required=False, recover_jobs=False),
        base_url="http://127.0.0.1",
        headers={"X-Kan-Web": "1"},
    )
    web = client.post("/api/v1/experiments", json=REQUEST)
    assert web.status_code == 200, web.text
    source = tmp_path / "request.json"
    raw = json.dumps(REQUEST, ensure_ascii=False)
    source.write_text(raw, encoding="utf-8-sig")
    full = CliRunner().invoke(app, ["experiment", str(source)])
    assert full.exit_code == 0, full.output
    assert json.loads(full.stdout) == web.json()
    compact = CliRunner().invoke(app, ["experiment", "-", "--summary", "--format", "json"], input=raw)
    assert compact.exit_code == 0, compact.output
    summary = json.loads(compact.stdout)
    assert not {"query", "rows", "scope_codes", "union_codes", "intersection_codes"} & summary.keys()
    assert (summary["scope_count"], summary["union_count"], summary["intersection_count"]) == (3, 2, 0)
    assert summary["compared_at"] == days[-2].isoformat()
    first, second = summary["variants"]
    assert first["coverage"]["missing"] == second["coverage"]["missing"] == 1
    assert first["matched_codes"] == ["000001"]
    assert second["matched_codes"] == ["000002"]
    assert second["near_miss"] == 1 and second["comparison"]["entered"] == 1
    counts = {**summary, "variants": [
        {key: value for key, value in variant.items() if key != "matched_codes"}
        for variant in summary["variants"]
    ]}
    for extra in ([], ["--summary"]):
        output = CliRunner().invoke(app, ["experiment", "-", "--counts-only", *extra], input=raw)
        assert output.exit_code == 0, output.output
        assert json.loads(output.stdout) == counts
        assert all(code not in output.stdout for code in REQUEST["codes"])
    for options, expected in [
        ({}, web.json()),
        ({"summary": True}, summary),
        ({"counts_only": True}, counts),
        ({"summary": True, "counts_only": True}, counts),
    ]:
        response = mcp._handle_request({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "kan_experiment", "arguments": {**REQUEST, **options}},
        })
        assert response["result"]["structuredContent"] == expected


def test_experiment_schema_and_mcp_contract():
    schema = CliRunner().invoke(app, ["experiment", "--schema"])
    assert schema.exit_code == 0
    assert json.loads(schema.stdout) == experiments.ExperimentRequest.model_json_schema()
    tool = mcp.TOOLS["kan_experiment"]
    assert tool.input_schema["properties"]["summary"]["default"] is False
    assert tool.input_schema["properties"]["counts_only"]["default"] is False
    assert tool.input_schema["required"] == ["variants"]
    assert tool.output_schema["type"] == "object"
    assert len(tool.output_schema["anyOf"]) == 2
    with pytest.raises(ValueError, match="summary"):
        tool.handler({**REQUEST, "summary": "false"})


@pytest.mark.parametrize("args", [
    [], ["--schema", "-"], ["-", "--open", "--summary"], ["-", "--port", "8877"],
    ["-"], ["missing-file.json"], ["-", "--open", "--counts-only"], ["--schema", "--counts-only"],
])
def test_experiment_rejects_invalid_inputs_without_echoing_content(args):
    result = CliRunner().invoke(app, ["experiment", *args], input='{"variants":"private-input"}')
    assert result.exit_code == 2
    assert json.loads(result.stdout)["error"]["code"] == "invalid_params"
    assert "private-input" not in result.stdout


def test_experiment_open_prefills_only_the_authenticated_session(monkeypatch):
    from kan.web import server

    monkeypatch.setattr(experiments, "run_experiment", lambda _: pytest.fail("unexpected run"))
    monkeypatch.setattr("kan.cli.experiment_cmds.DEFAULT_WEB_PORT", 0)
    monkeypatch.setattr(server.secrets, "token_urlsafe", lambda _: "experiment-test-session")
    monkeypatch.setattr(server.webbrowser, "open", lambda _: pytest.fail("unexpected browser"))
    captured = []

    def start(instance, sockets):
        captured.append(instance.config.app)

    monkeypatch.setattr(server.uvicorn.Server, "run", start)
    result = CliRunner().invoke(
        app, ["experiment", "-", "--open", "--no-browser"], input=json.dumps(REQUEST)
    )
    assert result.exit_code == 0, result.output
    assert "000001" not in result.stdout
    parts = urlsplit(result.stdout.split()[-1])
    assert parts.path == "/experiments"
    assert parse_qs(parts.query) == {SESSION_QUERY_NAME: ["experiment-test-session"]}
    client = TestClient(captured[0], base_url="http://127.0.0.1")
    endpoint = "/api/v1/experiments/prefill"
    assert client.get(endpoint).status_code == 401
    loaded = client.get(endpoint, headers={SESSION_HEADER_NAME: "experiment-test-session"})
    assert loaded.json() == experiments.ExperimentRequest.model_validate(REQUEST).model_dump(mode="json")
