"""使用 JSON 编写、校验和运行研究程序。"""
from __future__ import annotations

import json
import os
import sys
from enum import StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory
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
    timeline: Annotated[bool, typer.Option("--timeline", help="为输入程序开启逐日变化，完整结果含各日名单")] = False,
    plan: Annotated[bool, typer.Option("--plan", help="只读预检各来源所需截面及缺失日期")] = False,
    freeze_scope: Annotated[bool, typer.Option("--freeze-scope", help="导出固定当前成员、简称和行业的可运行程序，保留截止日，不保存行情")] = False,
    events_jsonl: Annotated[Path | None, typer.Option("--events-jsonl", help="将全部主事件逐行导出到新文件，独立于明细分页")] = None,
    check: Annotated[bool, typer.Option("--check", help="只校验结构、类型和公式，不读取行情")] = False,
    from_group: Annotated[list[str] | None, typer.Option("--from-group", help="配合 --from-result 指定 program 对照组或 experiment 条件组，experiment 必填")] = None,
    from_result: Annotated[str | None, typer.Option("--from-result", help="用上次 trend、program 或 experiment 的命中名单限定范围")] = None,
    sync: Annotated[bool, typer.Option("--sync", help="先从已配置的数据源补齐所需行情和指数")] = False,
    summary: Annotated[bool, typer.Option("--summary", help="保留统计和当前命中代码，省略逐日代码")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="保留覆盖和统计，不列名单")] = False,
    fmt: Annotated[ProgramFormat | None, typer.Option("--format", help="默认输出 JSON")] = None,
) -> None:
    """组合日线、财报、分钟和市场条件，支持历史范围、参数实验与成交模拟。

    kan program --example pullback --event "then(breakout, pullback, 5)" | kan program - --check

    kan program --example regime --event "放量 and 上涨占比 > 50" | kan program - --plan

    kan program study.json --freeze-scope > frozen.json

    kan program frozen.json --summary

    kan program study.json --summary --events-jsonl events.jsonl

    kan program study.json --timeline > days.json

    kan schema --section program --format json 查看函数，改用 --section metrics 查看字段。
    """
    from kan.service.programs import (
        ResearchProgram,
        freeze_program_scope,
        plan_program,
        program_examples,
        program_output,
        run_program,
    )

    if from_group and from_result is None:
        _fail("--from-group 需要配合 --from-result")
    if event is not None and example is None:
        _fail("--event 仅在 --example 导出模板时使用。")
    if sum([examples, example is not None, schema, file is not None]) != 1:
        _fail("请指定文件、-、--examples、--example 名称或 --schema 其中一项。")
    mode_count = sum((check, plan, freeze_scope))
    execution_options = sync or summary or counts_only or events_jsonl is not None
    if file is None:
        if mode_count or execution_options or timeline or from_result is not None:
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
    if mode_count > 1 or (mode_count and execution_options):
        _fail("--check、--plan 和 --freeze-scope 请分别使用，不能搭配同步、精简或逐行导出选项。")
    if events_jsonl is not None and (str(events_jsonl) == "-" or events_jsonl.exists()):
        _fail("--events-jsonl 需要一个新文件路径，不覆盖已有文件。")
    if file == from_result == "-":
        _fail("程序和上次结果不能同时从标准输入读取。")
    try:
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        request = ResearchProgram.model_validate_json(raw.decode("utf-8-sig"))
        if timeline:
            from kan.domain.programs import ProgramAnalysis

            request.analysis = request.analysis or ProgramAnalysis()
            request.analysis.timeline = True
        if from_result is not None:
            from kan.cli.trend_cmds import _codes_from_result

            if request.frozen_scope is not None:
                _fail("程序已固定范围，使用 --from-result 前请先移除 frozen_scope。")
            if request.universe != "all":
                _fail("--from-result 需要程序使用默认全市场范围。")
            request = ResearchProgram.model_validate({
                **request.model_dump(), "universe": "codes", "codes": _codes_from_result(from_result, groups=from_group),
            })
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        if error["loc"] == ("event",) and error["type"] in {"string_too_short", "missing"}:
            _fail("请填写 event 条件，或在导出模板时用 --event 指定公式。")
        location = ".".join(map(str, error["loc"])) or "程序"
        if error["loc"][:2] == ("frozen_scope", "members"):
            location = "frozen_scope.members"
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
        if plan:
            typer.echo(plan_program(request).model_dump_json())
            return
        if freeze_scope:
            typer.echo(freeze_program_scope(request).model_dump_json())
            return
        if events_jsonl is None:
            result = run_program(request, sync=sync)
        else:
            # 同目录临时文件写完才发布，硬链接排除运行期间被抢占的目标名。
            from kan.domain.programs import ProgramRow

            with TemporaryDirectory(dir=events_jsonl.parent) as folder:
                tmp = Path(folder) / "events"
                with tmp.open("w", encoding="utf-8") as stream:
                    def write_event(row: ProgramRow) -> None:
                        stream.write(row.model_dump_json() + "\n")

                    result = run_program(request, sync=sync, on_event=write_event)
                tmp.chmod(0o600)
                os.link(tmp, events_jsonl)
        typer.echo(json.dumps(program_output(result, summary=summary, counts_only=counts_only), ensure_ascii=False, separators=(",", ":")))
    except (OSError, ValueError, RuntimeError) as exc:
        _fail(str(exc), invalid=False)
