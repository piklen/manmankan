"""从文件或标准输入读取多组条件，执行或在本机网页编辑。"""

from __future__ import annotations

import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Never

import typer
from pydantic import ValidationError

from kan.app import app
from kan.cli.web_cmds import DEFAULT_WEB_PORT
from kan.infra.log import redact_text
from kan.storage import export


class ExperimentFormat(StrEnum):
    json = "json"


def _fail(message: str, *, invalid: bool = True) -> Never:
    payload = export.error_payload(
        "experiment",
        code="invalid_params" if invalid else "experiment_failed",
        message=redact_text(message),
        hint="kan experiment --schema" if invalid else None,
    )
    typer.echo(export.to_json(payload))
    raise typer.Exit(2 if invalid else 1)


@app.command()
def experiment(
    request_file: Annotated[
        str | None, typer.Argument(help="请求 JSON 文件，- 表示读取标准输入")
    ] = None,
    summary: Annotated[
        bool, typer.Option("--summary", help="仅输出覆盖、交并集数量和各组命中代码")
    ] = False,
    counts_only: Annotated[
        bool, typer.Option("--counts-only", help="仅看计数，不列代码，优先于 --summary")
    ] = False,
    sync: Annotated[
        bool, typer.Option("--sync", help="先补齐各组所需的日线、市值和换手率截面")
    ] = False,
    schema: Annotated[
        bool, typer.Option("--schema", help="只输出请求的 JSON Schema")
    ] = False,
    fmt: Annotated[
        ExperimentFormat | None, typer.Option("--format", help="运行结果默认输出 JSON")
    ] = None,
    open_web: Annotated[
        bool, typer.Option("--open", help="在本机网页预填条件，编辑后再运行")
    ] = False,
    port: Annotated[
        int | None, typer.Option("--port", min=1, max=65535, help="指定网页端口")
    ] = None,
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="配合 --open 只打印访问地址")
    ] = False,
) -> None:
    """在同一范围和日期对照多组条件，默认返回逐股结果。

    全市场可先用 kan experiment request.json --counts-only 看覆盖和命中数。
    需要各组命中代码时改用 --summary。用 kan study catalog 查询指标。

    每组 variants 都需填写 name 和 conditions，组内条件全部满足才计为命中。
    形态距离需要指定参照，请单独使用 kan trend。
    """
    from kan.service.experiments import ExperimentRequest, run_experiment, summarize_experiment

    if schema:
        if request_file is not None or summary or counts_only or sync or open_web or no_browser or port is not None:
            _fail("--schema 仅用于查看请求结构。")
        typer.echo(export.to_json(ExperimentRequest.model_json_schema()))
        return
    if request_file is None:
        _fail("请指定请求 JSON 文件，或传 - 从标准输入读取。")
    if (no_browser or port is not None) and not open_web:
        _fail("--port 和 --no-browser 仅用于 --open。")
    if open_web and (summary or counts_only or sync or fmt is not None):
        _fail("--open 只预填网页，不能同时指定 --counts-only、--summary、--sync 或 --format。")

    try:
        raw = sys.stdin.buffer.read() if request_file == "-" else Path(request_file).read_bytes()
        request = ExperimentRequest.model_validate_json(raw.decode("utf-8-sig"))
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        field = ".".join(map(str, error["loc"])) or "请求"
        _fail(f"{field} · {error['msg'].removeprefix('Value error, ')}")
    except UnicodeDecodeError:
        _fail("请求文件须为 UTF-8 编码。")
    except OSError as exc:
        _fail(f"无法读取请求文件 · {exc.strerror}")

    try:
        if open_web:
            from kan.web.server import run_server

            run_server(port=port or DEFAULT_WEB_PORT, open_browser=not no_browser, experiment=request)
            return
        if sync:
            from kan.service.experiments import sync_experiment_history

            sync_experiment_history(request)
        result = run_experiment(request)
        output = summarize_experiment(result, counts_only=counts_only) if summary or counts_only else result
        typer.echo(output.model_dump_json())
    except (OSError, ValueError, RuntimeError) as exc:
        _fail(str(exc), invalid=False)
