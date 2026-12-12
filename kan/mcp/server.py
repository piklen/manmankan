"""manmankan CLI 的 MCP server。

server 只包装现有 CLI 命令，不复制业务逻辑。MCP client 拿到的合规文案和数据
契约应与终端用户一致。
"""
from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from typer.testing import CliRunner

from kan import __version__
from kan.domain.cohorts import CohortRequest
from kan.domain.discovery import DiscoveryQuery, DiscoveryResult
from kan.domain.dossier import DossierReport, DossierRequest
from kan.domain.observation import ObservationSaveRequest
from kan.domain.research import ResearchBundle, ResearchRequest
from kan.infra.log import redact_text
from kan.infra.stdio import utf8_pipes
from kan.service import follow, observation, programs
from kan.service.cohorts import cohort_output, run_cohorts
from kan.service.discovery import discover_market
from kan.service.dossier import run_dossier
from kan.service.experiments import (
    ExperimentRequest,
    ExperimentResult,
    ExperimentSummary,
    run_experiment,
    summarize_experiment,
)
from kan.service.replay import replay_output
from kan.service.schema_service import VALID_SCHEMA_SECTIONS
from kan.service.trend_audit import TrendProgramRequest
from kan.service.trend_search import TrendSearchQuery, TrendSearchResult, search_trends
from kan.service.trend_summary import TrendCounts, TrendSummary, summarize_trends

SERVER_NAME = "manmankan"
SERVER_VERSION = __version__
PROTOCOL_VERSION = "2025-06-18"
DEFAULT_HTTP_PATH = "/mcp"
LOCAL_HTTP_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], dict[str, Any]]
    output_schema: dict[str, Any] | None = None


DEFAULT_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": True,
}


def _run_kan(args: list[str]) -> dict[str, Any]:
    """Run kan CLI in-process and return captured output."""
    from kan.cli import app

    runner = CliRunner()
    result = runner.invoke(app, args, env={"KAN_NO_BOOT_BANNER": "1"})
    return {
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def _str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return list(value)
    raise ValueError("expected string list")


def _bool_flag(args: list[str], flag: str, value: Any) -> None:
    if value:
        args.append(flag)


def _optional_arg(args: list[str], flag: str, value: Any) -> None:
    if value is not None:
        args.extend([flag, str(value)])


def _kan_scan(payload: dict[str, Any]) -> dict[str, Any]:
    args = ["scan", "--format", str(payload.get("format") or "json")]
    codes = payload.get("codes")
    if codes is not None:
        if isinstance(codes, list):
            args.extend(["--codes", ",".join(str(x) for x in codes)])
        else:
            args.extend(["--codes", str(codes)])
    _optional_arg(args, "--industry", payload.get("industry"))
    _optional_arg(args, "--theme", payload.get("theme"))
    _optional_arg(args, "--hot", payload.get("hot"))
    _optional_arg(args, "--group", payload.get("group"))
    _bool_flag(args, "--high", payload.get("high"))
    _bool_flag(args, "--signal", payload.get("signal"))
    _bool_flag(args, "--exclude-st", payload.get("exclude_st"))
    _bool_flag(args, "--only-holdings", payload.get("only_holdings"))
    return _run_kan(args)


def _kan_find(payload: dict[str, Any]) -> dict[str, Any]:
    args = ["find", "--format", str(payload.get("format") or "json")]
    for key, flag in (
        ("codes", "--codes"),
        ("industry", "--industry"),
        ("theme", "--theme"),
        ("hot", "--hot"),
        ("group", "--group"),
        ("sort", "--sort"),
        ("fields", "--fields"),
        ("since", "--since"),
    ):
        value = payload.get(key)
        if value is None:
            continue
        if key == "codes" and isinstance(value, list):
            value = ",".join(str(x) for x in value)
        if key == "fields" and isinstance(value, list):
            value = ",".join(str(x) for x in value)
        args.extend([flag, str(value)])
    for key, flag in (
        ("pos", "--pos"),
        ("gain", "--gain"),
        ("ma_bias", "--ma-bias"),
        ("moneyflow", "--moneyflow"),
        ("moneyflow_daily", "--moneyflow-daily"),
        ("moneyflow_days", "--moneyflow-days"),
        ("pe", "--pe"),
        ("pb", "--pb"),
        ("turnover", "--turnover"),
        ("market_cap", "--market-cap"),
        ("volume_ratio", "--volume-ratio"),
        ("roe", "--roe"),
        ("rsi", "--rsi"),
        ("macd_dif", "--macd-dif"),
        ("macd", "--macd"),
        ("kdj_j", "--kdj-j"),
        ("streak", "--streak"),
        ("winner", "--winner"),
        ("holders", "--holders"),
        ("top10", "--top10"),
        ("north", "--north"),
        ("resonance", "--resonance"),
        ("atr_pct", "--atr-pct"),
        ("up_days", "--up-days"),
        ("rs_index", "--rs-index"),
        ("rs_board", "--rs-board"),
    ):
        for value in _str_list(payload.get(key)):
            args.extend([flag, value])
    for key, flag in (("limit", "--limit"), ("offset", "--offset")):
        _optional_arg(args, flag, payload.get(key))
    _bool_flag(args, "--all", payload.get("all"))
    _bool_flag(args, "--any", payload.get("any"))
    _bool_flag(args, "--compact", payload.get("compact"))
    _bool_flag(args, "--dry-run", payload.get("dry_run"))
    _bool_flag(args, "--explain", payload.get("explain"))
    _bool_flag(args, "--agent-summary", payload.get("agent_summary"))
    _bool_flag(args, "--snapshot", payload.get("snapshot"))
    _bool_flag(args, "--exclude-st", payload.get("exclude_st"))
    _bool_flag(args, "--exclude-star", payload.get("exclude_star"))
    _bool_flag(args, "--exclude-bj", payload.get("exclude_bj"))
    _bool_flag(args, "--only-holdings", payload.get("only_holdings"))
    return _run_kan(args)


def _kan_info(payload: dict[str, Any]) -> dict[str, Any]:
    code = payload.get("code")
    if not isinstance(code, str) or not code.strip():
        raise ValueError("code is required")
    args = ["info", code, "--format", str(payload.get("format") or "json")]
    return _run_kan(args)


def _kan_examples(_payload: dict[str, Any]) -> dict[str, Any]:
    return _run_kan(["examples"])


def _kan_schema(payload: dict[str, Any]) -> dict[str, Any]:
    args = ["schema", "--format", str(payload.get("format") or "json")]
    _optional_arg(args, "--section", payload.get("section"))
    _bool_flag(args, "--compact", payload.get("compact"))
    return _run_kan(args)


def _kan_fields(payload: dict[str, Any]) -> dict[str, Any]:
    args = ["fields", "list", "--format", str(payload.get("format") or "json")]
    return _run_kan(args)


def _kan_index(payload: dict[str, Any]) -> dict[str, Any]:
    args = ["index", "--format", str(payload.get("format") or "json")]
    for code in _str_list(payload.get("codes")):
        args.append(code)
    _optional_arg(args, "--period", payload.get("period"))
    _optional_arg(args, "--days", payload.get("days"))
    return _run_kan(args)


def _kan_screen_then_hydrate(payload: dict[str, Any]) -> dict[str, Any]:
    """One MCP call for explicit screen filters plus requested field hydration."""
    delegated = dict(payload)
    delegated["format"] = "json"
    delegated["fields"] = (
        payload.get("hydrate_fields")
        or payload.get("fields")
        or "@core,@valuation,@moneyflow,@technical"
    )
    delegated.pop("hydrate_fields", None)
    return _kan_find(delegated)


def _model_result(value: BaseModel | dict[str, Any]) -> dict[str, Any]:
    """把直接 application-service 结果适配为既有 MCP renderer 输入。"""
    return {
        "exit_code": 0,
        "stdout": value.model_dump_json() if isinstance(value, BaseModel) else json.dumps(
            value, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
        ),
        "stderr": "",
    }


class _ProgramToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)
    catalog: programs.ProgramSection | None = Field(default=None, description="单独传此参数，只查一项分析的输入结构。trace 位于 analysis.audit.trace。")
    report: programs.ProgramSection | None = Field(default=None, description="只返回指定分析与覆盖。audit 统计，trace 反例，profiles 对比，factors 因子，similar 相似案例，segments 产业或风格，timeline 逐日统计")
    program: dict[str, Any] | None = Field(
        default=None, description="研究程序 JSON 对象。无参数调用本工具可获取函数、示例和完整输入 schema。",
    )
    plan: bool = Field(default=False, description="只查看所需数据和本机缺口，不补数或运行程序。请勿同时开启其他选项。")
    check: bool = Field(default=False, description="只校验语法和参数，返回规范化程序。请勿同时开启其他选项。")
    freeze_scope: bool = Field(default=False, description="固定本机当前成员、简称和行业，填入截止日。返回可直接作为 program 再运行的对象，不保存行情。请勿同时开启其他选项。")
    sync: bool = Field(default=False, description="执行前补齐程序所需的缺失数据。默认只读本机缓存。")
    summary: bool = Field(default=False, description="精简输出，保留命中代码与统计。")
    counts_only: bool = Field(default=False, description="只输出统计和覆盖情况，省略代码名单。优先于 summary。")


class _ReplayInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)
    record: dict[str, Any] = Field(description="已保存的程序完整结果对象，不接受本机路径")
    report: programs.ProgramSection | None = None
    verify: bool = False
    definition: bool = False
    summary: bool = False
    counts_only: bool = False


def _kan_replay(payload: dict[str, Any]) -> dict[str, Any]:
    opts = _ReplayInput.model_validate(payload)
    output = replay_output(opts.record, **opts.model_dump(exclude={"record"}))
    return _model_result(output)


class _CohortInput(CohortRequest):
    sync: bool = Field(default=False, strict=True, description="显式补齐日线，默认只读本机")
    summary: bool = Field(default=False, strict=True, description="含逐日统计，不列代码、理由和逐股明细")
    counts_only: bool = Field(default=False, strict=True, description="只看全期统计，优先于 summary")


def _kan_cohorts(payload: dict[str, Any]) -> dict[str, Any]:
    options = _CohortInput.model_validate(payload)
    result = run_cohorts(options, sync=options.sync)
    return _model_result(cohort_output(result, summary=options.summary, counts_only=options.counts_only))


class _DossierInput(DossierRequest):
    sync: bool = Field(default=False, strict=True, description="显式补齐所选财务来源，默认只读本机")


def _kan_dossier(payload: dict[str, Any]) -> dict[str, Any]:
    options = _DossierInput.model_validate(payload)
    result = run_dossier(options, sync=options.sync)
    response = _model_result(result.model_dump(mode="json", exclude_none=True))
    response["exit_code"] = 0 if result.ok else 1
    return response


def _kan_trend_program(payload: dict[str, Any]) -> dict[str, Any]:
    program = TrendProgramRequest.model_validate(payload).to_program()
    return _model_result(program.model_dump(mode="json", exclude_defaults=True))


def _kan_program(payload: dict[str, Any]) -> dict[str, Any]:
    if not payload:
        return _model_result(programs.program_catalog())
    options = _ProgramToolInput.model_validate(payload)
    if options.catalog:
        if len(payload) != 1:
            raise ValueError("catalog 只用于单独查询分析定义")
        return _model_result(programs.report_schema(options.catalog))
    if options.program is None:
        raise ValueError("请提供 program 对象；查询目录请使用空参数 {}")
    mode_count = sum((options.check, options.plan, options.freeze_scope))
    if options.report and (mode_count or options.summary):
        raise ValueError("report 只用于执行分析，不与 check、plan、freeze_scope 或 summary 混用")
    if mode_count > 1 or (mode_count and (options.sync or options.summary or options.counts_only)):
        raise ValueError("check、plan 和 freeze_scope 请分别使用，不能同时开启 sync、summary 或 counts_only")
    try:
        program = programs.ResearchProgram.model_validate(options.program)
    except ValidationError as exc:
        # 避免把完整输入、代码池或公式内容带入协议错误。
        error = exc.errors(include_input=False, include_url=False)[0]
        field = ".".join(["program", *map(str, error["loc"])])
        if error["loc"][:2] == ("frozen_scope", "members"):
            field = "program.frozen_scope.members"
        raise ValueError(f"{field} 无效：{error['msg']}") from None
    if options.check:
        return _model_result({"valid": True, "program": program.model_dump(mode="json")})
    if options.plan:
        return _model_result(programs.plan_program(program).model_dump(mode="json"))
    if options.freeze_scope:
        return _model_result(programs.freeze_program_scope(program))
    programs.check_section(program, options.report, options.counts_only)
    result = programs.run_program(program, sync=options.sync)
    return _model_result(programs.program_output(
        result, summary=options.summary, counts_only=options.counts_only, report=options.report,
    ))


class _FollowToolInput(follow.FollowRequest):
    sync: bool = Field(default=False, strict=True, description="显式补齐日线和基准，默认只读本机缓存")
    summary: bool = Field(default=False, strict=True, description="保留名单和汇总，不列逐股路径")
    counts_only: bool = Field(default=False, strict=True, description="只看统计，省略名单。优先于 summary。")


def _kan_follow(payload: dict[str, Any]) -> dict[str, Any]:
    options = _FollowToolInput.model_validate(payload)
    request = follow.FollowRequest.model_validate(options.model_dump(exclude={"sync", "summary", "counts_only"}))
    result = follow.run_follow(request, sync=options.sync)
    return _model_result(follow.follow_output(result, summary=options.summary, counts_only=options.counts_only))


class _ExperimentToolInput(ExperimentRequest):
    model_config = ConfigDict(hide_input_in_errors=True)
    summary: bool = Field(default=False, strict=True, description="仅返回覆盖、交并集数量和各组命中代码")
    counts_only: bool = Field(default=False, strict=True, description="只看计数，省略命中代码。优先于 summary。")
    sync: bool = Field(default=False, strict=True, description="本次先补齐各组条件需要的缺失数据，再运行对照")


def _kan_experiment(payload: dict[str, Any]) -> dict[str, Any]:
    options = _ExperimentToolInput.model_validate(payload)
    request = ExperimentRequest.model_validate(options.model_dump(exclude={"summary", "counts_only", "sync"}))
    if options.sync:
        from kan.service.experiments import sync_experiment_history

        sync_experiment_history(request)
    result = run_experiment(request)
    if options.summary or options.counts_only:
        return _model_result(summarize_experiment(result, counts_only=options.counts_only))
    return _model_result(result)


class _TrendToolInput(TrendSearchQuery):
    model_config = ConfigDict(hide_input_in_errors=True)
    sync: bool = Field(default=False, strict=True, description="本次执行先补齐所需交易日的缺失截面，不保存到查询条件")
    summary: bool = Field(default=False, strict=True, description="精简结果保留覆盖、全部命中代码、连续段与指定指标，不返回完整行情序列")
    counts_only: bool = Field(default=False, strict=True, description="仅返回日期、覆盖、缺口、对照计数及说明，不列代码。优先于 summary。")


def _kan_trend(payload: dict[str, Any]) -> dict[str, Any]:
    # 与 CLI --codes 一致。显式传空名单也按代码池校验，避免复筛退回全市场。
    if "codes" in payload and "universe" not in payload:
        payload = {**payload, "universe": "codes"}
    request = _TrendToolInput.model_validate(payload)
    query = TrendSearchQuery.model_validate(request.model_dump(exclude={"sync", "summary", "counts_only"}))
    if request.sync:
        from kan.service.trend_search import sync_trend_history

        sync_trend_history(query)
    result = search_trends(query)
    if request.summary or request.counts_only:
        return _model_result(summarize_trends(result, counts_only=request.counts_only))
    return _model_result(result)


def _kan_discover(payload: dict[str, Any]) -> dict[str, Any]:
    return _model_result(discover_market(DiscoveryQuery.model_validate(payload)))


def _kan_observe(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action")
    if action not in {"list", "show", "save", "review"}:
        raise ValueError("action 必须为 list / show / save / review")
    if action == "save":
        request = ObservationSaveRequest.model_validate({key: value for key, value in payload.items() if key != "action"})
        return _model_result(observation.save_observation(request))
    if action == "list":
        return {"exit_code": 0, "stdout": json.dumps({"observations": [item.model_dump(mode="json") for item in observation.list_observations()]}, ensure_ascii=False), "stderr": ""}
    observation_id = payload.get("id")
    if not isinstance(observation_id, str) or not observation_id:
        raise ValueError("show / review 需要明确观察 id")
    if action == "show":
        return _model_result(observation.get_observation(observation_id))
    if action == "review":
        cutoff = payload.get("as_of")
        return _model_result(observation.review_observation(observation_id, date.fromisoformat(cutoff) if cutoff else None))
    raise ValueError("action 必须为 list / show / save / review")


def _kan_research(payload: dict[str, Any]) -> dict[str, Any]:
    from kan.service.research_service import build_research_bundle

    bundle = build_research_bundle(ResearchRequest.model_validate(payload))
    result = _model_result(bundle)
    result["exit_code"] = 0 if bundle.ok else 1
    return result










def _kan_hold(payload: dict[str, Any]) -> dict[str, Any]:
    action = str(payload.get("action") or "overview")
    if action in ("overview", "list"):
        args = ["hold", "--format", str(payload.get("format") or "json")]
        _bool_flag(args, "--no-refresh", payload.get("no_refresh"))
        _bool_flag(args, "--mask", payload.get("mask"))
        return _run_kan(args)
    if action == "add":
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is required for hold add")
        args = ["hold", "add", code]
        _optional_arg(args, "--cost", payload.get("cost"))
        _optional_arg(args, "--shares", payload.get("shares"))
        _optional_arg(args, "--name", payload.get("name"))
        _bool_flag(args, "--add", payload.get("add"))
        return _run_kan(args)
    if action == "reduce":
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is required for hold reduce")
        args = ["hold", "reduce", code]
        _optional_arg(args, "--shares", payload.get("shares"))
        return _run_kan(args)
    if action == "remove":
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is required for hold remove")
        return _run_kan(["hold", "remove", code])
    if action == "cash":
        amount = payload.get("amount")
        if amount is None:
            raise ValueError("amount is required for hold cash")
        return _run_kan(["hold", "cash", str(amount)])
    raise ValueError(f"unsupported hold action: {action}")


_OBSERVATION_SAVE_SCHEMA = ObservationSaveRequest.model_json_schema()

TOOLS = {
    "kan_observe": ToolSpec(
        name="kan_observe",
        description="保存用户明确要求保留的观察，或读取/复看已有观察。save需要固定日期query，保存行业下钻时保留原query并单独传industry；保存已浏览事实须传对应组的expected_fingerprint；review只比较原/新共同完整成员，不覆盖原事实。不得自动替用户创建观察、候选或判断。",
        input_schema={
            **_OBSERVATION_SAVE_SCHEMA, "title": "ObservationAction", "required": ["action"],
            "properties": {
                **_OBSERVATION_SAVE_SCHEMA["properties"],
                "action": {"type": "string", "enum": ["list", "show", "save", "review"]},
                "id": {"type": "string", "description": "show/review的观察ID"},
                "as_of": {"type": "string", "format": "date", "description": "明确复看日；不填使用最近收盘"},
            },
        },
        handler=_kan_observe,
    ),
    "kan_discover": ToolSpec(
        name="kan_discover",
        description="观察完整范围的涨跌分布、行业和成员相对范围中位涨跌的百分点差、相邻等长窗口参与变化及固定成员轨迹。全部统计保留分母、缺口与成员，不预置选股条件或推荐评分。与 Web、CLI 共用同一结果。",
        input_schema=DiscoveryQuery.model_json_schema(),
        handler=_kan_discover,
        output_schema=DiscoveryResult.model_json_schema(),
    ),
    "kan_replay": ToolSpec(
        name="kan_replay",
        description="重读完整程序结果。默认只返回覆盖与摘要标识。report 提取已有单项证据，definition 提取固定实际截止日的程序，verify 才用本机资料复算并列出变化部分。大文件在本机用 kan replay 直接读取。",
        input_schema=_ReplayInput.model_json_schema(),
        handler=_kan_replay,
    ),
    "kan_cohorts": ToolSpec(
        name="kan_cohorts",
        description="跨多个原始日期核对原池、指定分组和同日其余成员的后续路径。允许分组重叠，保留当时的理由和反证，统计同批等权变化与完整率。按日期传 batches，每批含 date、pool 和 groups。",
        input_schema=_CohortInput.model_json_schema(),
        handler=_kan_cohorts,
    ),
    "kan_dossier": ToolSpec(
        name="kan_dossier",
        description="按 as_of 核对一至二十只股票的多季财务变化与披露时间线。只看截止日前披露的资料。可另传有来源的 events。view 选 latest 查看最近一期，timeline 只核对披露和事件。",
        input_schema=_DossierInput.model_json_schema(),
        handler=_kan_dossier,
        output_schema=DossierReport.model_json_schema(),
    ),
    "kan_trend_program": ToolSpec(
        name="kan_trend_program",
        description="只做转换。source 传趋势筛选请求、完整结果或摘要，mode 为 screen 保留联合条件，audit 核对每项贡献。输出可直接作为 kan_program 的 program。保留筛选前范围。",
        input_schema={
            "type": "object", "additionalProperties": False, "required": ["source"],
            "properties": {
                "source": {"type": "object"}, "mode": {"type": "string", "enum": ["screen", "audit"]},
                "lookback_days": {"type": "integer", "minimum": 1, "maximum": 252},
                "windows": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 120}},
            },
        },
        handler=_kan_trend_program,
    ),
    "kan_program": ToolSpec(
        name="kan_program",
        description="可编程日线研究。空参数 {} 查看函数和模板。按明确条件填写 program.event。支持历史名册、市场环境、财报、估值、资金、周月及分钟、参数实验与成交模拟。analysis 内可启用 audit 条件贡献和反例、profiles 走势与同行、factors 因子检验、similar 相似案例、segments 风格与题材、timeline 名单变化。大样本用 analysis.only=true 跳过主事件明细，report 只取单项。check、plan、freeze_scope 分别校验、预检、固定范围。默认只读，sync=true 才补数据。counts_only 只看统计，summary 保留命中代码，逐日代码只在完整结果中。",
        input_schema=_ProgramToolInput.model_json_schema(),
        handler=_kan_program,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_follow": ToolSpec(
        name="kan_follow",
        description="追踪原名单之后的日线变化。把原 trend 或 program 的 matched_codes 传给 codes，原 as_of 传给 event_date。追踪逐日分组时取同一行的 date 和 codes.entered、codes.continued 或 codes.exited。本次 as_of 仅限定观察截止日，不重筛。可用 windows 指定窗口，benchmark 核对同期超额，例如 000300.SH 或 ETF:510300.SH。默认只读，sync=true 才补数据。支持 summary 或 counts_only。",
        input_schema=_FollowToolInput.model_json_schema(),
        handler=_kan_follow,
        output_schema={
            "type": "object",
            **TypeAdapter(follow.FollowResult | follow.FollowSummary | follow.FollowStats).json_schema(),
        },
    ),
    "kan_experiment": ToolSpec(
        name="kan_experiment",
        description="同一范围和交易日对照多组明确条件。variants 每组填写唯一名称和条件，组内取交集。形态距离请用 kan_trend。默认保留逐股证据。大范围先用 counts_only=true 看覆盖、匹配和交并集数量，需要命中代码时改用 summary=true。可用 compare_to 核对跨日变化。仅 sync=true 时先补齐所需数据，不保存研究。",
        input_schema=_ExperimentToolInput.model_json_schema(),
        handler=_kan_experiment,
        output_schema={
            "type": "object",
            **TypeAdapter(ExperimentResult | ExperimentSummary).json_schema(),
        },
    ),
    "kan_trend": ToolSpec(
        name="kan_trend",
        description="按用户条件筛选日线。可用 kan_schema(section=metrics) 查询字段、窗口与第二参数。boards 限定板块，conditions 逐条按字面比较（up_days lte 2 包含 0 天）。columns 仅展示市值、换手等指标，缺值不剔除。compare_to 核对跨日变化。大范围先用 counts_only=true 看计数，改用 summary=true 获取连续段、指标和 matched_codes。复筛把 matched_codes 作为 codes 传入，空名单不执行。仅 sync=true 时补数。",
        input_schema=_TrendToolInput.model_json_schema(),
        handler=_kan_trend,
        output_schema={
            "type": "object",
            **TypeAdapter(TrendSearchResult | TrendSummary | TrendCounts).json_schema(),
        },
    ),
    "kan_research": ToolSpec(
        name="kan_research",
        description="Build a bounded stock research evidence bundle with per-dimension dates, sources, units and explicit gaps. Does not call an LLM or read holdings.",
        input_schema=ResearchRequest.model_json_schema(),
        handler=_kan_research,
        output_schema=ResearchBundle.model_json_schema(),
    ),
    "kan_scan": ToolSpec(
        name="kan_scan",
        description="Scan watchlist, code pool, industry, theme, or hot list positions.",
        input_schema={
            "type": "object",
            "properties": {
                "codes": {"description": "Comma string or list of 6-digit stock codes"},
                "industry": {"type": "string"},
                "theme": {"type": "string"},
                "hot": {"type": "string", "enum": ["rank", "surge"]},
                "group": {"type": "string"},
                "high": {"type": "boolean"},
                "signal": {"type": "boolean"},
                "exclude_st": {"type": "boolean"},
                "only_holdings": {"type": "boolean"},
                "format": {"type": "string", "enum": ["json", "md"]},
            },
        },
        handler=_kan_scan,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_find": ToolSpec(
        name="kan_find",
        description="Run manmankan find DSL and return structured matches.",
        input_schema={
            "type": "object",
            "properties": {
                "codes": {"description": "Comma string or list of 6-digit stock codes"},
                "all": {"type": "boolean"},
                "pos": {"description": "List like 360:lt:10"},
                "gain": {"description": "List like 20:gt:5"},
                "ma_bias": {"description": "List like 20:lt:-3"},
                "moneyflow": {"description": "List like gt:10000"},
                "moneyflow_daily": {"description": "List like gt:1000"},
                "moneyflow_days": {"description": "List like gt:3"},
                "pe": {"description": "List like lt:20"},
                "pb": {"description": "List like lt:2"},
                "roe": {"description": "List like gt:10"},
                "rsi": {"description": "List like lt:30"},
                "streak": {"description": "List like gte:3"},
                "fields": {"description": "Field preset/path list, e.g. @core,@moneyflow"},
                "agent_summary": {"type": "boolean"},
                "dry_run": {"type": "boolean"},
                "explain": {"type": "boolean"},
                "snapshot": {"type": "boolean"},
                "since": {"type": "string"},
                "sort": {"type": "string"},
                "limit": {"type": "integer"},
                "offset": {"type": "integer"},
                "compact": {"type": "boolean"},
                "any": {"type": "boolean"},
                "exclude_st": {"type": "boolean"},
                "only_holdings": {"type": "boolean"},
                "format": {"type": "string", "enum": ["json", "md"]},
            },
        },
        handler=_kan_find,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_screen_then_hydrate": ToolSpec(
        name="kan_screen_then_hydrate",
        description=(
            "Run explicit find filters and hydrate requested objective fields in one call; "
            "does not add ranking, scoring, or buy/sell advice."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "codes": {"description": "Comma string or list of 6-digit stock codes"},
                "industry": {"type": "string"},
                "theme": {"type": "string"},
                "hot": {"type": "string", "enum": ["rank", "surge"]},
                "all": {"type": "boolean"},
                "pos": {"description": "List like 180:lt:20"},
                "gain": {"description": "List like 30:gt:10"},
                "moneyflow": {"description": "List like gt:0"},
                "pe": {"description": "List like lt:20"},
                "pb": {"description": "List like lt:3"},
                "rsi": {"description": "List like lt:30"},
                "hydrate_fields": {
                    "description": "Field preset/path list, default @core,@valuation,@moneyflow,@technical",
                },
                "agent_summary": {"type": "boolean"},
                "limit": {"type": "integer"},
                "offset": {"type": "integer"},
                "sort": {"type": "string"},
            },
        },
        handler=_kan_screen_then_hydrate,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_info": ToolSpec(
        name="kan_info",
        description="Return one stock's position, valuation, moneyflow, and limit facts.",
        input_schema={
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "format": {"type": "string", "enum": ["json", "md"]},
            },
            "required": ["code"],
        },
        handler=_kan_info,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_hold": ToolSpec(
        name="kan_hold",
        description="Record or query real holdings facts; outputs objective P/L and position context.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["overview", "list", "add", "reduce", "remove", "cash"],
                },
                "code": {"type": "string"},
                "cost": {"type": "number"},
                "shares": {"type": "integer"},
                "name": {"type": "string"},
                "add": {"type": "boolean"},
                "amount": {"type": "number"},
                "no_refresh": {"type": "boolean"},
                "mask": {"type": "boolean"},
                "format": {"type": "string", "enum": ["json", "md"]},
            },
        },
        handler=_kan_hold,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_examples": ToolSpec(
        name="kan_examples",
        description="Show end-to-end manmankan workflows.",
        input_schema={"type": "object", "properties": {}},
        handler=_kan_examples,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_schema": ToolSpec(
        name="kan_schema",
        description="读取接口契约。section=metrics 查询日线指标、单位、窗口和第二参数。find 查询财务等筛选字段。",
        input_schema={
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "enum": list(VALID_SCHEMA_SECTIONS),
                },
                "compact": {"type": "boolean"},
                "format": {"type": "string", "enum": ["json", "md"]},
            },
        },
        handler=_kan_schema,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_fields": ToolSpec(
        name="kan_fields",
        description="List find JSON field presets and field whitelist.",
        input_schema={
            "type": "object",
            "properties": {"format": {"type": "string", "enum": ["json", "md"]}},
        },
        handler=_kan_fields,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
    "kan_index": ToolSpec(
        name="kan_index",
        description="Return objective index_daily position rows for common A-share indexes.",
        input_schema={
            "type": "object",
            "properties": {
                "codes": {"description": "Index code list, e.g. 000001.SH"},
                "period": {"type": "integer"},
                "days": {"type": "integer"},
                "format": {"type": "string", "enum": ["json", "md"]},
            },
        },
        handler=_kan_index,
        output_schema=DEFAULT_OUTPUT_SCHEMA,
    ),
}


def _tool_list() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "inputSchema": spec.input_schema,
            "outputSchema": spec.output_schema or DEFAULT_OUTPUT_SCHEMA,
        }
        for spec in TOOLS.values()
    ]


def _redact_json_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [_redact_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _redact_json_value(item) for key, item in value.items()}
    return value


def _structured_content(stdout: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(stdout)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    return _redact_json_value(parsed)


def _text_result(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("stdout") or "")
    structured = _structured_content(text)
    if payload.get("stderr"):
        text += ("\n" if text else "") + str(payload["stderr"])
    text = redact_text(text)
    result = {
        "content": [{"type": "text", "text": text}],
        "isError": int(payload.get("exit_code") or 0) != 0,
    }
    if structured is not None:
        result["structuredContent"] = structured
    return result


def _handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": _tool_list()}}
    if method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        spec = TOOLS.get(str(name))
        if spec is None:
            return _error(req_id, -32602, f"unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _error(req_id, -32602, "arguments must be an object")
        try:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": _text_result(spec.handler(arguments)),
            }
        except ValidationError as e:
            # 避免将整份研究记录、原始代码池或自由文本回显到错误里。
            issue = e.errors(include_input=False, include_url=False)[0]
            location = str(issue["loc"][0]) if issue["loc"] else str(name)
            return _error(req_id, -32603, f"{location} · {issue['msg']}")
        except Exception as e:
            return _error(req_id, -32603, f"{type(e).__name__}: {e}")
    return _error(req_id, -32601, f"method not found: {method}")


def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": redact_text(message)},
    }


def is_local_http_host(host: str) -> bool:
    """HTTP transport 默认只绑定本机，降低 DNS rebinding 暴露面。"""
    return host.lower() in LOCAL_HTTP_HOSTS


def _normalize_endpoint_path(path: str) -> str:
    if not path.startswith("/"):
        raise ValueError("MCP HTTP path 必须以 / 开头")
    if len(path) > 1 and path.endswith("/"):
        return path.rstrip("/")
    return path


def _origin_key(origin: str) -> tuple[str, str, int] | None:
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return parsed.scheme, parsed.hostname.lower(), port


def _allowed_origin_keys(
    *,
    host: str,
    port: int,
    allow_origins: list[str] | None = None,
) -> set[tuple[str, str, int]]:
    hosts = {host.lower()}
    if is_local_http_host(host):
        hosts.update(LOCAL_HTTP_HOSTS)
    keys = {("http", item, port) for item in hosts}
    for origin in allow_origins or []:
        key = _origin_key(origin)
        if key is not None:
            keys.add(key)
    return keys


def _origin_allowed(origin: str | None, allowed: set[tuple[str, str, int]]) -> bool:
    if not origin:
        return True
    key = _origin_key(origin)
    return key in allowed if key is not None else False


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def make_http_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    path: str = DEFAULT_HTTP_PATH,
    allow_origins: list[str] | None = None,
) -> ThreadingHTTPServer:
    """创建复用 stdio handler 的本机 Streamable HTTP MCP endpoint。

    当前只实现 application/json 响应路径，不暴露长连接 SSE stream；因此 GET
    按 MCP Streamable HTTP transport 允许的形态返回 405。
    """
    endpoint_path = _normalize_endpoint_path(path)
    allowed_origins = _allowed_origin_keys(host=host, port=port, allow_origins=allow_origins)

    class MCPHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = f"{SERVER_NAME}-mcp/{SERVER_VERSION}"

        def log_message(self, _format: str, *_args: Any) -> None:
            return

        def _send_empty(self, status: HTTPStatus, headers: dict[str, str] | None = None) -> None:
            self.send_response(status.value)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _send_json(
            self,
            status: HTTPStatus,
            payload: dict[str, Any],
            headers: dict[str, str] | None = None,
        ) -> None:
            data = _json_bytes(payload)
            self.send_response(status.value)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("MCP-Protocol-Version", PROTOCOL_VERSION)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def _path_matches(self) -> bool:
            return _normalize_endpoint_path(urlsplit(self.path).path or "/") == endpoint_path

        def _origin_ok(self) -> bool:
            return _origin_allowed(self.headers.get("Origin"), allowed_origins)

        def do_POST(self) -> None:
            if not self._path_matches():
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    _error(None, -32004, f"未找到 MCP endpoint: {self.path}"),
                )
                return
            if not self._origin_ok():
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    _error(None, -32003, "本机 MCP HTTP transport 拒绝该 Origin header"),
                )
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length)
                request = json.loads(raw.decode("utf-8"))
                if not isinstance(request, dict):
                    raise ValueError("JSON-RPC body 必须是 object")
            except Exception as e:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    _error(None, -32700, f"{type(e).__name__}: {e}"),
                )
                return

            response = _handle_request(request)
            if response is None:
                self._send_empty(
                    HTTPStatus.ACCEPTED,
                    {"MCP-Protocol-Version": PROTOCOL_VERSION},
                )
                return
            self._send_json(HTTPStatus.OK, response)

        def do_GET(self) -> None:
            if not self._path_matches():
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    _error(None, -32004, f"未找到 MCP endpoint: {self.path}"),
                )
                return
            if not self._origin_ok():
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    _error(None, -32003, "本机 MCP HTTP transport 拒绝该 Origin header"),
                )
                return
            self._send_json(
                HTTPStatus.METHOD_NOT_ALLOWED,
                _error(None, -32005, "当前本机 MCP transport 暂不支持 SSE stream"),
                {"Allow": "POST"},
            )

        def do_DELETE(self) -> None:
            self._send_json(
                HTTPStatus.METHOD_NOT_ALLOWED,
                _error(None, -32005, "当前 MCP session 为无状态实现，不能删除"),
                {"Allow": "POST"},
            )

    return ThreadingHTTPServer((host, port), MCPHTTPHandler)


def serve_http(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    path: str = DEFAULT_HTTP_PATH,
    allow_origins: list[str] | None = None,
) -> None:
    """启动本机 Streamable HTTP MCP endpoint，直到用户中断。"""
    httpd = make_http_server(host, port, path=path, allow_origins=allow_origins)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


def serve(infile=None, outfile=None) -> None:
    """Run newline-delimited JSON-RPC over stdio."""
    if infile is None:
        infile = sys.stdin
        utf8_pipes(infile)
    if outfile is None:
        outfile = sys.stdout
        utf8_pipes(outfile)
    for line in infile:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
            resp = _handle_request(req)
        except Exception as e:
            resp = _error(None, -32700, f"{type(e).__name__}: {e}")
        if resp is None:
            continue
        outfile.write(json.dumps(resp, ensure_ascii=False, separators=(",", ":")) + "\n")
        outfile.flush()


def main() -> None:
    serve()


if __name__ == "__main__":  # pragma: no cover
    main()
