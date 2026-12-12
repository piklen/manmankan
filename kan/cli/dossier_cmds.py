"""按截止日读取多季财务变化与事件时间轴。"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Literal, Never

import typer
from pydantic import ValidationError

from kan.app import app
from kan.domain.dossier import DEFAULT_FIELDS, DOSSIER_FIELDS, DossierRequest, DossierView
from kan.storage import export


def _fail(message: str, invalid: bool = True) -> Never:
    typer.echo(export.to_json(export.error_payload(
        "dossier", code="invalid_params" if invalid else "dossier_failed", message=message,
        hint="kan dossier --help",
    )))
    raise typer.Exit(2 if invalid else 1)


@app.command()
def dossier(
    codes: Annotated[list[str], typer.Argument(help="1–20 个六位股票代码，可空格分隔")],
    as_of: Annotated[str, typer.Option("--as-of", help="截止自然日 YYYY-MM-DD，仅含此前已披露的记录")],
    quarters: Annotated[int, typer.Option("--quarters", help="最近 1–20 个连续报告期")] = 4,
    fields: Annotated[str, typer.Option(
        "--fields", help="逗号分隔，none 只读自带事件。可用字段 " + ", ".join(DOSSIER_FIELDS),
    )] = ",".join(DEFAULT_FIELDS),
    view: Annotated[DossierView, typer.Option("--view", help="full 完整、latest 最新一期、timeline 披露和事件")] = "full",
    timeline_limit: Annotated[int, typer.Option("--timeline-limit", help="每股最多返回的时间轴条数，1–200")] = 20,
    events: Annotated[str | None, typer.Option("--events", help="自带事件 JSON 数组文件，- 表示标准输入")] = None,
    sync: Annotated[bool, typer.Option("--sync", help="显式补齐所选财报来源，复用有效缓存")] = False,
    fmt: Annotated[Literal["json"], typer.Option("--format", help="默认输出 JSON")] = "json",
) -> None:
    """按截止日检查已披露的多季财务数据、单季变化及事件。默认只读本机。

    kan dossier 600519 --as-of 2025-10-31 --fields revenue,n_income_attr_p --view latest
    """
    from kan.service.dossier import run_dossier

    try:
        records = []
        if events is not None:
            raw = sys.stdin.buffer.read() if events == "-" else Path(events).read_bytes()
            records = json.loads(raw.decode("utf-8-sig"))
        request = DossierRequest.model_validate({
            "codes": codes, "as_of": as_of, "quarters": quarters, "view": view,
            "fields": [] if fields == "none" else [key.strip() for key in fields.split(",")],
            "events": records, "timeline_limit": timeline_limit,
        })
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        location = ".".join(map(str, error["loc"])) or "请求"
        _fail(f"{location} · {error['msg'].removeprefix('Value error, ')}")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        _fail("请提供可读取的 UTF-8 事件 JSON 数组文件。")
    try:
        report = run_dossier(request, sync=sync)
    except (OSError, ValueError, RuntimeError):
        _fail("读取财务来源失败，请核对本机缓存与数据源。", invalid=False)
    typer.echo(report.model_dump_json(exclude_none=True))
    if not report.ok:
        raise typer.Exit(1)
