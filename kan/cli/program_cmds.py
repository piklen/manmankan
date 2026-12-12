"""使用 JSON 编写、校验和运行研究程序。"""
from __future__ import annotations

import json
import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Never

import typer
from pydantic import ValidationError

from kan.app import app
from kan.infra.log import redact_text
from kan.storage import export


class ProgramFormat(StrEnum):
    json = "json"


def _fail(message: str, *, invalid: bool = True) -> Never:
    payload = export.error_payload(
        "program", code="invalid_params" if invalid else "program_failed",
        message=redact_text(message), hint="kan program --examples" if invalid else None,
    )
    typer.echo(export.to_json(payload))
    raise typer.Exit(2 if invalid else 1)


@app.command()
def program(
    file: Annotated[str | None, typer.Argument(help="研究程序 JSON 文件，- 表示标准输入")] = None,
    examples: Annotated[bool, typer.Option("--examples", help="列出内置示例")] = False,
    example: Annotated[str | None, typer.Option("--example", help="按名称导出模板，事件条件留空")] = None,
    event: Annotated[str | None, typer.Option("--event", help="导出模板时明确填写事件公式")] = None,
    schema: Annotated[bool, typer.Option("--schema", help="输出程序的 JSON Schema")] = False,
    check: Annotated[bool, typer.Option("--check", help="只校验结构、类型和公式，不读取行情")] = False,
    from_result: Annotated[str | None, typer.Option("--from-result", help="用上次 trend 或 program 的命中名单限定范围")] = None,
    sync: Annotated[bool, typer.Option("--sync", help="先从已配置的数据源补齐所需行情和指数")] = False,
    summary: Annotated[bool, typer.Option("--summary", help="只看覆盖、路径统计和当前命中代码")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="只看覆盖与路径统计，不列名单")] = False,
    fmt: Annotated[ProgramFormat | None, typer.Option("--format", help="默认输出 JSON")] = None,
) -> None:
    """组合指标、时序条件和横截面对照，统计事件后不同窗口的价格路径。

    kan program --example pullback --event "then(breakout, pullback, 5)" | kan program - --check

    kan program study.json --counts-only

    kan schema --section program --format json 查看函数，改用 --section metrics 查看字段。
    """
    from kan.service.programs import ResearchProgram, program_examples, program_output, run_program

    if event is not None and example is None:
        _fail("--event 仅在 --example 导出模板时使用。")
    if sum([examples, example is not None, schema, file is not None]) != 1:
        _fail("请指定文件、-、--examples、--example 名称或 --schema 其中一项。")
    if file is None:
        if check or sync or summary or counts_only or from_result is not None:
            _fail("运行参数需配合程序文件或标准输入。")
        if schema:
            typer.echo(export.to_json(ResearchProgram.model_json_schema()))
        elif examples:
            typer.echo(json.dumps([e.model_dump(exclude={"program"}) for e in program_examples()], ensure_ascii=False))
        else:
            for item in program_examples():
                if item.id == example:
                    if event is None:
                        typer.echo(item.program.model_dump_json(exclude_defaults=True, indent=2))
                        return
                    try:
                        ready = ResearchProgram.model_validate({**item.program.model_dump(), "event": event})
                    except ValidationError as exc:
                        _fail(str(exc.errors(include_input=False, include_url=False)[0]["msg"]).removeprefix("Value error, "))
                    typer.echo(ready.model_dump_json(exclude_defaults=True, indent=2))
                    return
            _fail("未找到示例，请用 kan program --examples 查看名称。")
        return
    if check and (sync or summary or counts_only):
        _fail("--check 不能与 --sync、--summary 或 --counts-only 同时使用。")
    if file == from_result == "-":
        _fail("程序和上次结果不能同时从标准输入读取。")
    try:
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        request = ResearchProgram.model_validate_json(raw.decode("utf-8-sig"))
        if from_result is not None:
            from kan.cli.trend_cmds import _codes_from_result

            if request.universe != "all":
                _fail("--from-result 需要程序使用默认全市场范围。")
            request = ResearchProgram.model_validate({
                **request.model_dump(), "universe": "codes", "codes": _codes_from_result(from_result),
            })
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        if error["loc"] == ("event",) and error["type"] in {"string_too_short", "missing"}:
            _fail("请填写 event 条件，或在导出模板时用 --event 指定公式。")
        location = ".".join(map(str, error["loc"])) or "程序"
        _fail(f"{location} · {error['msg'].removeprefix('Value error, ')}")
    except UnicodeDecodeError:
        _fail("程序文件须为 UTF-8 编码。")
    except OSError:
        _fail("无法读取程序文件，请检查路径和权限。")
    except ValueError as exc:
        _fail(str(exc))
    if check:
        typer.echo(export.to_json({"valid": True, "program": request.model_dump(mode="json")}))
        return
    try:
        result = run_program(request, sync=sync)
        typer.echo(json.dumps(program_output(result, summary=summary, counts_only=counts_only), ensure_ascii=False, separators=(",", ":")))
    except (OSError, ValueError, RuntimeError) as exc:
        _fail(str(exc), invalid=False)
