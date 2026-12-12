"""在完整原池上核对多批研究分组。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Literal, Never

import typer
from pydantic import ValidationError

from kan.app import app
from kan.infra.log import redact_text
from kan.storage import export


def _fail(message: str, *, invalid: bool = True) -> Never:
    typer.echo(export.to_json(export.error_payload(
        "cohorts", code="invalid_params" if invalid else "cohorts_failed",
        message=redact_text(message), hint="kan cohorts --schema" if invalid else None,
    )))
    raise typer.Exit(2 if invalid else 1)


@app.command()
def cohorts(
    file: Annotated[str | None, typer.Argument(help="分批原池和分组 JSON，- 表示标准输入")] = None,
    schema: Annotated[bool, typer.Option("--schema", help="输出请求的 JSON Schema")] = False,
    check: Annotated[bool, typer.Option("--check", help="校验原池、分组和日期结构，不读取行情")] = False,
    sync: Annotated[bool, typer.Option("--sync", help="补齐观察窗口所需的日线。默认只读本机缓存")] = False,
    summary: Annotated[bool, typer.Option("--summary", help="保留逐日统计，省略代码、理由和反证")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="仅保留跨日统计，优先于 --summary")] = False,
    fmt: Annotated[Literal["json"] | None, typer.Option("--format", help="默认输出 JSON")] = None,
) -> None:
    """核对多个事件日的原池与可重叠分组，按日期等权比较各组与同日原池、余组。

    kan cohorts batches.json --check

    kan cohorts batches.json --counts-only

    kan cohorts - --summary
    """
    from kan.domain.cohorts import CohortRequest
    from kan.service.cohorts import cohort_output, run_cohorts

    if schema:
        if file is not None or check or sync or summary or counts_only:
            _fail("--schema 请单独使用")
        typer.echo(export.to_json(CohortRequest.model_json_schema()))
        return
    if file is None:
        _fail("请指定分批名单 JSON 文件，或传 - 从标准输入读取")
    if check and (sync or summary or counts_only):
        _fail("--check 不读取行情，不能与同步或精简输出同时使用")
    try:
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        request = CohortRequest.model_validate_json(raw.decode("utf-8-sig"))
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        location = ".".join(map(str, error["loc"])) or "分批名单"
        _fail(f"{location} · {error['msg'].removeprefix('Value error, ')}")
    except UnicodeDecodeError:
        _fail("分批名单须为 UTF-8 编码")
    except OSError:
        _fail("无法读取分批名单，请检查文件路径和权限")
    if check:
        typer.echo(export.to_json({
            "valid": True, "dates": len(request.batches), "windows": request.windows,
            "observations": sum(len(b.pool) for b in request.batches),
        }))
        return
    try:
        output = cohort_output(run_cohorts(request, sync=sync), summary=summary, counts_only=counts_only)
        typer.echo(json.dumps(output, ensure_ascii=False, separators=(",", ":")))
    except (OSError, RuntimeError, ValueError) as exc:
        _fail(str(exc), invalid=False)
