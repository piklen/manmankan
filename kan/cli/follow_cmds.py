"""以先前结果的实际名单和选定日期为准，观察后续日线。"""

from __future__ import annotations

import json
import sys
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Never

import typer
from pydantic import ValidationError

from kan.app import app
from kan.infra.log import redact_text
from kan.storage import export


class FollowFormat(StrEnum):
    json = "json"


def read_matches(
    source: str, *, groups: list[str] | None = None, from_day: str | None = None, from_change: str | None = None,
) -> tuple[date, list[str]]:
    """本地命令可读文件或 stdin，MCP 仅接收显式日期和代码。"""
    from kan.service.follow import source_matches

    if groups and len(groups) != 1:
        raise ValueError("--from-group 只能指定一次")
    day = None
    if from_day is not None:
        try:
            day = date.fromisoformat(from_day)
        except ValueError:
            raise ValueError("--from-day 请填有效日期 YYYY-MM-DD") from None
        if day.isoformat() != from_day:
            raise ValueError("--from-day 请填有效日期 YYYY-MM-DD")
    try:
        if source == "-":
            raw = sys.stdin.buffer.read()
        else:
            path = Path(source)
            if not path.is_file():
                raise OSError
            raw = path.read_bytes()
    except OSError:
        raise ValueError("无法读取原结果，请检查文件和读取权限") from None
    return source_matches(raw, group=groups[0] if groups else None, from_day=day, from_change=from_change)


def _fail(message: str, *, invalid: bool = True) -> Never:
    payload = export.error_payload(
        "follow", code="invalid_params" if invalid else "follow_failed",
        message=redact_text(message), hint="kan follow --help" if invalid else None,
    )
    typer.echo(export.to_json(payload))
    raise typer.Exit(2 if invalid else 1)


@app.command()
def follow(
    file: Annotated[str | None, typer.Argument(help="trend、program 或 experiment 的完整或精简 JSON，- 表示标准输入")] = None,
    from_group: Annotated[list[str] | None, typer.Option("--from-group", help="取 program 对照组或 experiment 条件组的截止日命中名单，experiment 必填")] = None,
    from_day: Annotated[str | None, typer.Option("--from-day", help="选择 program 完整逐日结果中的交易日 YYYY-MM-DD，不能与 --from-group 同用")] = None,
    from_change: Annotated[str | None, typer.Option("--from-change", help="配合 --from-day 选择 matched 当日命中（默认）、entered 新增、continued 持续或 exited 退出")] = None,
    as_of: Annotated[str | None, typer.Option("--as-of", help="观察截止日 YYYY-MM-DD，默认最近已收盘交易日")] = None,
    windows: Annotated[list[str] | None, typer.Option("--windows", help="1–120 个交易日，最多 8 个窗口，默认 1,3,5,10,20")] = None,
    benchmark: Annotated[str | None, typer.Option("--benchmark", help="同期基准，例如 000300.SH 或 ETF:510300.SH")] = None,
    rise_pct: Annotated[float | None, typer.Option("--rise-pct", help="相对事件收盘首次上涨的幅度（正百分数）")] = None,
    fall_pct: Annotated[float | None, typer.Option("--fall-pct", help="相对事件收盘首次下跌的幅度（0 到 100 之间）")] = None,
    drawdown_pct: Annotated[float | None, typer.Option("--drawdown-pct", help="相对收盘峰值首次回撤的幅度（0 到 100 之间）")] = None,
    sync: Annotated[bool, typer.Option("--sync", help="显式补齐所需日线和基准。默认只读本机缓存")] = False,
    summary: Annotated[bool, typer.Option("--summary", help="保留原名单和各窗口统计，省略逐股明细")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="仅输出覆盖和统计，省略名单，优先于 --summary")] = False,
    fmt: Annotated[FollowFormat | None, typer.Option("--format", help="默认输出 JSON")] = None,
) -> None:
    """固定原结果的名单和事件日，核对随后各窗口的日线变化，不重筛。

    kan follow result.json --windows 1,3,5 --benchmark 000300.SH --summary

    kan follow experiment.json --from-group 回落组 --windows 1,5

    kan follow result.json --from-day 2026-05-07 --from-change entered --windows 1,5

    逐日追踪需要启用 analysis.timeline 的完整结果，以选定日为事件日。退出组当日已不满足条件，仍从该日收盘核对后续价格变化。
    原结果必须包含名单，不能使用 --counts-only 的输出。
    事件日至观察截止日最多 252 个交易日，包含首尾两日。未到期或缺行情的窗口不计入完整样本。
    """
    from kan.service.follow import FollowRequest, follow_output, run_follow

    if not file:
        _fail("请指定原结果 JSON 文件，或传 - 从标准输入读取。")
    try:
        event_date, codes = read_matches(file, groups=from_group, from_day=from_day, from_change=from_change)
        params = {
            "event_date": event_date, "codes": codes, "as_of": as_of, "benchmark": benchmark,
            "rise_pct": rise_pct, "fall_pct": fall_pct, "drawdown_pct": drawdown_pct,
        }
        if windows:
            items = [part.strip() for value in windows for part in value.split(",")]
            if not all(item.isascii() and item.isdecimal() and len(item) <= 3 for item in items):
                _fail("--windows 请填逗号分隔的交易日数，例如 1,3,5")
            params["windows"] = [int(item) for item in items]
        request = FollowRequest.model_validate(params)
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        location = ".".join(map(str, error["loc"])) or "参数"
        _fail(f"{location} · {error['msg'].removeprefix('Value error, ')}")
    except ValueError as exc:
        _fail(str(exc))
    try:
        output = follow_output(run_follow(request, sync=sync), summary=summary, counts_only=counts_only)
        typer.echo(json.dumps(output, ensure_ascii=False, separators=(",", ":")))
    except (OSError, ValueError, RuntimeError) as exc:
        _fail(str(exc), invalid=False)
