"""本地 Web 会话边界、现行 API 访问与已构建页面。"""
from __future__ import annotations

import re
import socket
from urllib.parse import parse_qs, urljoin, urlsplit

import pytest
from fastapi.testclient import TestClient

from kan.web.app import create_app
from kan.web.security import SESSION_HEADER_NAME, SESSION_QUERY_NAME, _safe_session_equal

_TEST_SESSION_TOKEN = "test-session-token"


def test_non_ascii_session_value_is_rejected_without_exception():
    assert not _safe_session_equal("测" * len(_TEST_SESSION_TOKEN), _TEST_SESSION_TOKEN)


def _client() -> TestClient:
    return TestClient(
        create_app(session_token=_TEST_SESSION_TOKEN, recover_jobs=False),
        base_url="http://127.0.0.1",
        headers={SESSION_HEADER_NAME: _TEST_SESSION_TOKEN},
    )


def _raw_client(*, follow_redirects: bool = True) -> TestClient:
    return TestClient(
        create_app(session_token=_TEST_SESSION_TOKEN, recover_jobs=False),
        base_url="http://127.0.0.1",
        follow_redirects=follow_redirects,
    )


def test_session_is_required_and_query_opens_authenticated_page() -> None:
    client = _raw_client(follow_redirects=False)

    unauthorized = client.get("/")
    assert unauthorized.status_code == 401
    assert "运行 kan 的终端" in unauthorized.text

    page = client.get(f"/?{SESSION_QUERY_NAME}={_TEST_SESSION_TOKEN}")
    assert page.status_code == 200
    assert "set-cookie" not in page.headers
    assert f'content="{_TEST_SESSION_TOKEN}"' in page.text
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert page.headers["referrer-policy"] == "no-referrer"


def test_page_reload_serves_only_an_empty_shell_without_session() -> None:
    client = _raw_client()
    headers = {"Accept": "text/html"}
    for path in ("/", "/stock/600519", "/static/example", "/data?tab=personal"):
        page = client.get(path, headers=headers)
        assert page.status_code == 200
        assert _TEST_SESSION_TOKEN not in page.text
        assert page.headers["cache-control"] == "no-store"
        assert "set-cookie" not in page.headers
    assert client.get("/static/example").status_code == 401
    assert client.get("/api/v1/watchlist", headers=headers).status_code == 401
    assert client.get(f"/?{SESSION_QUERY_NAME}=wrong", headers=headers).status_code == 401
    denied = client.get("/stock/600519", headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert denied.status_code == 403


def test_api_requires_current_web_session() -> None:
    response = _raw_client().get("/api/v1/meta")

    assert response.status_code == 401
    assert response.json()["error"] == "session required"


def test_other_loopback_port_cannot_reuse_browser_session() -> None:
    response = _client().get(
        "/api/v1/meta",
        headers={"Sec-Fetch-Site": "same-site"},
    )

    assert response.status_code == 403
    assert response.json()["error"] == "cross-site request not allowed"


def test_public_web_header_without_session_cannot_replay_write() -> None:
    response = _raw_client().post(
        "/api/v1/portfolio/cash",
        headers={"X-Kan-Web": "1"},
        json={"token": "must-not-write"},
    )

    assert response.status_code == 401
    assert response.json()["error"] == "session required"


def test_mutating_api_rejects_other_loopback_origin() -> None:
    response = _client().post(
        "/api/v1/studies/refresh",
        headers={
            "X-Kan-Web": "1",
            "Origin": "http://127.0.0.1:9999",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"] == "origin not allowed"


def test_get_with_forged_host_is_forbidden(monkeypatch) -> None:
    client = _client()

    response = client.get("/api/v1/meta", headers={"host": "evil.example"})

    assert response.status_code == 403
    assert response.json()["error"] == "host not allowed"


def test_mutating_api_requires_web_header() -> None:
    client = _client()

    response = client.post("/api/v1/meta")

    assert 400 <= response.status_code < 500


def test_spa_deep_routes_share_the_same_entry_shell() -> None:
    client = _client()

    for path in ("/", "/example", "/observations/example"):
        page = client.get(path)
        assert page.status_code == 200
        base = re.search(r'<base href="([^"]+)"', page.text)
        asset = re.search(r'<script[^>]+src="([^"]+)"', page.text)
        assert asset
        base_url = urljoin(str(page.url), base[1]) if base else str(page.url)
        response = client.get(urljoin(base_url, asset[1]))
        assert response.status_code == 200
        assert "javascript" in response.headers["content-type"]


@pytest.mark.parametrize("code,open_browser", [(None, False), ("000001", True)])
def test_server_uses_listening_loopback_socket_and_session(monkeypatch, capsys, code, open_browser):
    from kan.web import server

    opened = []
    monkeypatch.setattr(server, "create_app", lambda **_kwargs: object())
    monkeypatch.setattr(server.secrets, "token_urlsafe", lambda n: _TEST_SESSION_TOKEN)
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    monkeypatch.setattr(server.Thread, "start", lambda self: self.run())

    def fake_run(instance, sockets):
        listener, = sockets
        host, port = listener.getsockname()
        assert host == instance.config.host == "127.0.0.1"
        assert port == instance.config.port
        with socket.create_connection((host, port), timeout=1):
            pass
        assert instance.config.access_log is False
        url = capsys.readouterr().out.split()[-1]
        parts = urlsplit(url)
        assert parts.hostname == host
        assert parts.port == port
        assert parts.path == (f"/stock/{code}" if code else "/")
        assert parse_qs(parts.query) == {SESSION_QUERY_NAME: [_TEST_SESSION_TOKEN]}
        assert opened == ([url] if open_browser else [])

    monkeypatch.setattr(server.uvicorn.Server, "run", fake_run)
    server.run_server(port=0, open_browser=open_browser, code=code)


def test_used_port_does_not_recover_another_instances_jobs(monkeypatch):
    from kan.web import server

    monkeypatch.setattr(server, "create_app", lambda **_: pytest.fail("unexpected recovery"))
    with socket.create_server(("127.0.0.1", 0)) as listener, pytest.raises(RuntimeError, match="--port"):
        server.run_server(port=listener.getsockname()[1], open_browser=True)


def test_api_header_and_job_event_query_session(monkeypatch) -> None:
    monkeypatch.setattr("kan.web.api_v1.workspace_db.get_job", lambda _id: object())
    monkeypatch.setattr(
        "kan.web.api_v1.job_service.iter_job_events",
        lambda _id: iter(['event: job\ndata: {"status":"succeeded"}\n\n']),
    )
    client = _raw_client()
    api = client.get("/api/v1/meta", headers={SESSION_HEADER_NAME: _TEST_SESSION_TOKEN})
    events = client.get(f"/api/v1/jobs/sample/events?{SESSION_QUERY_NAME}={_TEST_SESSION_TOKEN}")
    api_query = client.get(f"/api/v1/meta?{SESSION_QUERY_NAME}={_TEST_SESSION_TOKEN}")
    assert api.status_code == 200
    assert events.status_code == 200
    assert "succeeded" in events.text
    assert api_query.status_code == 401


def test_unversioned_api_is_not_served() -> None:
    response = _client().get("/api/scan")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_found"
