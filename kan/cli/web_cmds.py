"""本地网页与个股直达。"""
from __future__ import annotations

import re
from typing import Annotated

import typer

from kan.app import app
from kan.cli.helpers import _print_err

DEFAULT_WEB_PORT = 8876


@app.command()
def web(
    code: Annotated[
        str | None,
        typer.Argument(help="六位股票代码，留空打开首页"),
    ] = None,
    port: Annotated[
        int,
        typer.Option("--port", min=1, max=65535, help="本地端口"),
    ] = DEFAULT_WEB_PORT,
    no_open: Annotated[
        bool,
        typer.Option("--no-open", help="只显示本次访问地址，不自动打开浏览器"),
    ] = False,
) -> None:
    """打开本机网页。可直接运行 kan 或 kan 600519，按 Ctrl+C 停止。"""
    if code is not None and not re.fullmatch("[0-9]{6}", code):
        raise typer.BadParameter("请输入六位股票代码，例如 000001。", param_hint="CODE")

    from kan.web.server import run_server

    try:
        run_server(port=port, open_browser=not no_open, code=code)
    except RuntimeError as e:
        _print_err(f"❌ {e}")
        raise typer.Exit(1) from e
