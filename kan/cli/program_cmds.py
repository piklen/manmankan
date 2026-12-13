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
from kan.service.local_programs import save_local_program
from kan.service.program_feedback import program_feedback
from kan.service.program_views import PageView, program_brief, result_page
from kan.service.programs import ProgramSection
from kan.service.trend_audit import TrendMode
from kan.storage import export


class ProgramFormat(StrEnum):
    json = "json"


def _fail(message: str, *, invalid: bool = True, hint: str | None = None) -> Never:
    payload = export.error_payload(
        "program", code="invalid_params" if invalid else "program_failed",
        message=redact_text(message), hint=hint,
    )
    typer.echo(export.to_json(payload))
    raise typer.Exit(2 if invalid else 1)


def _validation_failure(exc: ValidationError) -> Never:
    issue = program_feedback(exc)
    payload = export.error_payload("program", code=issue["code"], message=redact_text(issue["message"]),
                                   hint=redact_text(issue["hint"]))
    payload["error"]["field"] = issue["field"]
    typer.echo(export.to_json(payload))
    raise typer.Exit(2)


@app.command()
def program(
    file: Annotated[str | None, typer.Argument(help="研究程序 JSON 文件，- 表示标准输入")] = None,
    examples: Annotated[bool, typer.Option("--examples", help="列出内置示例")] = False,
    example: Annotated[str | None, typer.Option("--example", help="按名称导出模板，事件条件留空")] = None,
    event: Annotated[str | None, typer.Option("--event", help="导出模板时明确填写事件公式")] = None,
    schema: Annotated[bool, typer.Option("--schema", help="输出程序的 JSON Schema")] = False,
    timeline: Annotated[bool, typer.Option("--timeline", help="为输入程序开启逐日变化，完整结果含各日名单")] = False,
    report: Annotated[ProgramSection | None, typer.Option(
        "--report", help="仅返回指定分析与覆盖，省去完整股票池和逐日代码。逐股反例选 trace",
    )] = None,
    plan: Annotated[bool, typer.Option("--plan", help="离线核对复权连续性、来源截面与缺失日期")] = False,
    freeze_scope: Annotated[bool, typer.Option("--freeze-scope", help="导出固定当前成员、简称和行业的可运行程序，保留截止日，不保存行情")] = False,
    events_jsonl: Annotated[Path | None, typer.Option("--events-jsonl", help="将全部主事件逐行导出到新文件，独立于明细分页")] = None,
    save_run: Annotated[Path | None, typer.Option("--save-run", help="另存完整结果到新文件，供 kan replay 和网页导入")] = None,
    brief: Annotated[bool, typer.Option("--brief", help="仅返回覆盖、关键统计与少量样本，原定义和长名单省略")] = False,
    to_web: Annotated[bool, typer.Option("--to-web", help="明确将完整结果保存到网页的「本机研究」，返回概览和编号")] = False,
    check: Annotated[bool, typer.Option("--check", help="只校验结构、类型和公式，不读取行情")] = False,
    from_trend: Annotated[TrendMode | None, typer.Option(
        "--from-trend", help="将趋势查询或结果转成研究程序，screen 保留联合条件，audit 核对条件贡献",
    )] = None,
    lookback: Annotated[int | None, typer.Option("--lookback", min=1, max=1260, help="转换时的历史交易日数")] = None,
    windows: Annotated[str | None, typer.Option("--windows", help="转换时的观察窗口，逗号分隔")] = None,
    from_group: Annotated[list[str] | None, typer.Option("--from-group", help="配合 --from-result 指定 program 对照组或 experiment 条件组，experiment 必填")] = None,
    from_result: Annotated[str | None, typer.Option("--from-result", help="用上次 trend、program 或 experiment 的命中名单限定范围")] = None,
    sync: Annotated[bool, typer.Option("--sync", help="补齐所需数据并同批复查复权断点")] = False,
    summary: Annotated[bool, typer.Option("--summary", help="保留统计和当前命中代码，省略逐日代码")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="保留覆盖和统计，不列名单")] = False,
    fmt: Annotated[ProgramFormat | None, typer.Option("--format", help="默认输出 JSON")] = None,
) -> None:
    """研究条件贡献、走势与同行、因子、相似案例、风格与题材。

    kan program study.json --brief --save-run run.json

    kan program study.json --to-web

    kan program --example pullback --event "then(breakout, pullback, 5)" | kan program - --check

    kan program --example regime --event "放量 and 上涨占比 > 50" | kan program - --plan

    kan program study.json --freeze-scope > frozen.json

    kan program frozen.json --summary

    kan program study.json --summary --events-jsonl events.jsonl

    kan program study.json --timeline > days.json

    kan program study.json --report audit --save-run run.json

    kan schema --section program --format json 查看函数，改用 --section metrics 查看字段。
    """
    from kan.service.programs import (
        ResearchProgram,
        check_section,
        freeze_program_scope,
        plan_program,
        program_examples,
        program_output,
        report_schema,
        run_program,
    )

    if from_trend and (not file or check or plan or freeze_scope or timeline or sync or summary
                       or counts_only or report or events_jsonl or from_result or save_run or brief or to_web):
        _fail("--from-trend 只转换文件或标准输入。可加 --lookback 和 --windows，运行请将输出交给 kan program -。")
    if (lookback is not None or windows is not None) and not from_trend:
        _fail("--lookback 和 --windows 仅在 --from-trend 转换时使用。")
    if from_group and from_result is None:
        _fail("--from-group 需要配合 --from-result")
    if event is not None and example is None:
        _fail("--event 仅在 --example 导出模板时使用。")
    if sum([examples, example is not None, schema, file is not None]) != 1:
        _fail("请指定文件、-、--examples、--example 名称或 --schema 其中一项。")
    mode_count = sum((check, plan, freeze_scope))
    execution_options = sync or summary or counts_only or brief or to_web or (report and not schema) or events_jsonl is not None or save_run is not None
    if (brief or to_web) and (report or summary or counts_only):
        _fail("--brief 和 --to-web 输出概览，请与 --report、--summary、--counts-only 分开使用。")
    if report and summary:
        _fail("--report 和 --summary 请分别使用，单项报告不含截止日完整名单。")
    if file is None:
        if mode_count or execution_options or timeline or from_result is not None:
            _fail("运行参数需配合程序文件或标准输入。")
        if schema:
            typer.echo(export.to_json(report_schema(report) if report else ResearchProgram.model_json_schema()))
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
                        _validation_failure(exc)
                    typer.echo(ready.model_dump_json(exclude_defaults=True, indent=2))
                    return
            _fail("未找到示例，请用 kan program --examples 查看名称。")
        return
    if mode_count > 1 or (mode_count and execution_options):
        _fail("--check、--plan 和 --freeze-scope 请分别使用，不能搭配同步、精简或逐行导出选项。")
    if events_jsonl is not None and (str(events_jsonl) == "-" or events_jsonl.exists()):
        _fail("--events-jsonl 需要一个新文件路径，不覆盖已有文件。")
    if save_run is not None:
        if str(save_run) == "-" or save_run.exists() or not save_run.parent.is_dir():
            _fail("--save-run 需要已有目录下的新文件路径，不覆盖已有文件。")
        if events_jsonl and save_run.resolve() == events_jsonl.resolve():
            _fail("--save-run 和 --events-jsonl 需要不同的文件路径。")
    if file == from_result == "-":
        _fail("程序和上次结果不能同时从标准输入读取。")
    try:
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        if from_trend:
            from kan.service.trend_audit import TrendProgramRequest

            try:
                lengths = [int(n) for n in windows.split(",")] if windows is not None else None
            except ValueError:
                _fail("--windows 请填写逗号分隔的整数")
            try:
                source = json.loads(raw.decode("utf-8-sig"))
            except json.JSONDecodeError:
                _fail("请检查趋势筛选 JSON 格式")
            conversion = TrendProgramRequest.model_validate({
                "source": source, "mode": from_trend, "lookback_days": lookback or 1, "windows": lengths,
            })
            try:
                converted = conversion.to_program()
            except ValueError as exc:
                _fail(str(exc))
            typer.echo(converted.model_dump_json(exclude_defaults=True, indent=2))
            return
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
        if from_trend:
            _fail("请检查趋势筛选输入和转换参数。", hint="使用筛选定义或带 query 的结果，形态参照无法等价转换。")
        _validation_failure(exc)
    except UnicodeDecodeError:
        _fail("程序文件须为 UTF-8 编码。")
    except OSError:
        _fail("无法读取程序文件，请检查路径和权限。")
    except ValueError as exc:
        _fail(str(exc))
    try:
        check_section(request, report, counts_only)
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
        if save_run is not None:
            with TemporaryDirectory(dir=save_run.parent) as folder:
                tmp = Path(folder) / "result"
                tmp.write_text(result.model_dump_json(), encoding="utf-8")
                tmp.chmod(0o600)
                os.link(tmp, save_run)
        output = program_brief(result) if brief or to_web else program_output(
            result, summary=summary, counts_only=counts_only, report=report,
        )
        if to_web:
            output["saved"] = save_local_program(result).model_dump(mode="json")
        typer.echo(json.dumps(output, ensure_ascii=False, separators=(",", ":")))
    except (OSError, ValueError, RuntimeError) as exc:
        _fail(str(exc), invalid=False)


@app.command()
def replay(
    file: Annotated[str, typer.Argument(help="研究程序的完整结果 JSON，- 表示标准输入")],
    brief: Annotated[bool, typer.Option("--brief", help="查看覆盖和关键统计")] = False,
    to_web: Annotated[bool, typer.Option("--to-web", help="把完整结果留在当前本机网页，不重新计算")] = False,
    page: Annotated[PageView | None, typer.Option("--page", help="只看一页截止日命中、历史明细或命中代码")] = None,
    offset: Annotated[int | None, typer.Option("--offset", min=0, help="在已保存明细中跳过的条数")] = None,
    limit: Annotated[int | None, typer.Option("--limit", min=1, max=100, help="每页条数，默认 10")] = None,
    verify: Annotated[bool, typer.Option("--verify", help="用本机资料按原截止日复算，列出发生变化的部分")] = False,
    definition: Annotated[bool, typer.Option("--program", help="导出带实际截止日的研究程序")] = False,
    report: Annotated[ProgramSection | None, typer.Option("--report", help="只读取指定报告，不重新运行")] = None,
    summary: Annotated[bool, typer.Option("--summary", help="提取摘要，保留当前命中代码")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="只看统计和覆盖，不列代码名单")] = False,
    fmt: Annotated[ProgramFormat | None, typer.Option("--format", help="默认输出 JSON")] = None,
) -> None:
    """重读已保存的程序结果，默认只看日期、覆盖与摘要标识。

    kan replay run.json --report trace

    kan replay run.json --program | kan program - --plan

    kan replay run.json --verify
    """
    from kan.service.replay import read_result, replay_output

    try:
        if sum([bool(page), brief or to_web, verify or definition or summary or counts_only or bool(report)]) > 1:
            raise ValueError("分页、概览及其他输出请分别使用")
        if not page and (offset is not None or limit is not None):
            raise ValueError("--offset 和 --limit 需要 --page")
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        record = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(record, dict):
            raise ValueError("请提供完整研究结果对象")
        if page:
            output = result_page(read_result(record), page, offset=offset or 0, limit=limit or 10)
        elif brief or to_web:
            result = read_result(record)
            output = program_brief(result)
            if to_web:
                output["saved"] = save_local_program(result).model_dump(mode="json")
        else:
            output = replay_output(
                record, verify=verify, definition=definition, report=report, summary=summary, counts_only=counts_only,
            )
    except (UnicodeDecodeError, json.JSONDecodeError):
        message = "请提供 UTF-8 编码的完整研究结果 JSON"
    except (OSError, ValueError, RuntimeError) as exc:
        message = redact_text(str(exc))
    else:
        typer.echo(export.to_json(output))
        if verify and not output["identical"]:
            raise typer.Exit(1)
        return
    typer.echo(export.to_json(export.error_payload(
        "replay", code="replay_failed", message=message, hint="kan replay --help",
    )))
    raise typer.Exit(2)
