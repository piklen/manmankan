"""本机网页启动器。"""

from __future__ import annotations

import secrets
import socket
import webbrowser
from threading import Thread
from typing import TYPE_CHECKING
from urllib.parse import urlencode

import uvicorn

from kan.web.app import create_app
from kan.web.security import SESSION_QUERY_NAME

if TYPE_CHECKING:
    from kan.service.experiments import ExperimentRequest

WEB_HOST = "127.0.0.1"


def run_server(
    port: int,
    open_browser: bool,
    *,
    code: str | None = None,
    experiment: ExperimentRequest | None = None,
) -> None:
    """保留绑定的回环套接字，浏览器连接时已经可以接收请求。"""
    try:
        listener = socket.create_server((WEB_HOST, port))
    except OSError as e:
        raise RuntimeError(
            f"无法使用本机端口 {port}。请查看已启动的窗口，或用 kan --port 指定其他端口。"
        ) from e
    with listener:
        port = listener.getsockname()[1]
        session_token = secrets.token_urlsafe(32)
        config = uvicorn.Config(
            create_app(session_token=session_token, experiment=experiment),
            host=WEB_HOST,
            port=port,
            log_level="warning",
            access_log=False,
        )
        path = f"/stock/{code}" if code else "/"
        if experiment is not None:
            path = "/experiments"
        query = urlencode({SESSION_QUERY_NAME: session_token})
        url = f"http://{WEB_HOST}:{port}{path}?{query}"
        print("慢慢看 · 仅限本机访问 · 按 Ctrl+C 停止", flush=True)
        print(f"本次访问地址（请勿分享） {url}", flush=True)
        if open_browser:
            # 个别浏览器会等到页面关闭才返回，不能阻塞服务主线程。
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        uvicorn.Server(config).run(sockets=[listener])
