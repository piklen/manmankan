"""当前趋势筛选 CLI；与 Web 共用条件和计算。"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter, ValidationError

from kan.app import app
from kan.domain.market_study import (
    SECONDARY_PARAMETERS,
    StudyColumn,
    StudyCondition,
    StudyField,
    StudyReference,
)
from kan.render.trend import factor_value, swing_phase
from kan.service.market_study import FIELD_CATALOG
from kan.service.trend_search import (
    ListingBoard,
    TrendSearchQuery,
    TrendSearchResult,
    save_trend_search,
    search_trends,
)
from kan.service.trend_summary import TrendSummary, recheck_query, summarize_trends


class TrendFormat(StrEnum):
    terminal = "terminal"
    json = "json"


class TrendUniverse(StrEnum):
    all = "all"
    personal = "personal"
    codes = "codes"


class TrendComparison(StrEnum):
    gte = "gte"
    eq = "eq"
    lte = "lte"


class SwingStructure(StrEnum):
    up = "up"
    down = "down"
    mixed = "mixed"


def _codes_from_result(source: str) -> list[str]:
    """只从已匹配的行取代码。不接受裸名单、查询计划或缺少明细的统计。"""
    from kan.service.programs import ProgramResult, ProgramSummary

    try:
        if source == "-":
            raw = sys.stdin.buffer.read()
        else:
            path = Path(source)
            if not path.is_file():
                raise OSError
            raw = path.read_bytes()
        data = raw.decode("utf-8-sig")
        payload = json.loads(data)
        if isinstance(payload, dict) and "first_date" in payload and "summaries" in payload:
            if "current" in payload:
                codes = payload.pop("matched_codes", None)
                full = ProgramResult.model_validate_json(json.dumps(payload), strict=True)
                matched = [row.symbol for row in full.current]
                if ((codes is not None and codes != matched) or len(set(full.scope_codes)) != full.coverage.total
                        or not set(matched).issubset(full.scope_codes) or any(r.date != full.as_of for r in full.current)):
                    raise ValueError
                result = ProgramSummary.model_validate({**full.model_dump(include=set(ProgramSummary.model_fields)),
                                                          "matched_codes": matched})
            else:
                result = ProgramSummary.model_validate_json(data, strict=True)
            codes = result.matched_codes
            coverage = result.coverage
            if (not codes or len(codes) != len(set(codes)) or len(codes) != coverage.matched
                    or coverage.matched > coverage.evaluated or coverage.missing < 0
                    or coverage.total != coverage.evaluated + coverage.missing
                    or any(not re.fullmatch("[0-9]{6}", code) for code in codes)):
                raise ValueError
            return result.matched_codes
        previous: TrendSummary | TrendSearchResult = TypeAdapter(TrendSummary | TrendSearchResult).validate_json(data, strict=True)
    except OSError:
        raise ValueError("--from-result 无法读取文件，请检查文件和读取权限") from None
    except (ValueError, RecursionError):
        # 不回显路径或请求内容，尤其是校验异常中的原始持仓、股票池。
        raise ValueError("--from-result 需要 kan trend 或 kan program 的非空完整 JSON 或 --summary 输出") from None

    return recheck_query(previous).codes


def _option_items(values: list[str] | None) -> list[str]:
    return [part.strip() for arg in values or [] for part in arg.split(",")]


def _metric_error(exc: ValidationError, field: str) -> str:
    error = exc.errors(include_url=False, include_input=False)[0]
    return {
        "field": f"未知指标 {field}；可运行 kan study catalog 查看指标目录",
        "operator": "比较符必须是 gt、gte、lt、lte 或 eq",
        "window": "窗口必须是 2 到 360 的整数，事件天数可查 1 日",
        "secondary": f"第二参数必须是整数，{SECONDARY_PARAMETERS.get(field, '范围 1 到 360')}",
        "value": "阈值必须是有限数值",
    }.get(str(error["loc"][0]) if error["loc"] else "", str(error["msg"]).removeprefix("Value error, "))


def _metric_parts(text: str, option: str) -> dict[str, str]:
    """--where 在与 --show 相同的指标参数后追加比较符和阈值。"""
    parts = [part.strip() for part in text.split(":")]
    suffix = ["operator", "value"] if option == "--where" else []
    count = len(parts) - len(suffix)
    if not 1 <= count <= 3:
        if option == "--where":
            raise ValueError("--where 格式为 字段[:窗口[:第二参数]]:比较:数值，例如 ma_spread_pct:5:10:gt:0")
        raise ValueError("--show 格式为 字段[:窗口[:第二参数]]，例如 ma_change_pct:20:5")
    keys = ["field", "window", "secondary"][:count] + suffix
    return dict(zip(keys, parts, strict=True))


def _show_column(text: str) -> StudyColumn:
    data = _metric_parts(text, "--show")
    try:
        return StudyColumn.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"--show {text!r} 无效：{_metric_error(exc, data['field'])}") from exc


def _where_condition(text: str) -> StudyCondition:
    data = _metric_parts(text, "--where")
    try:
        return StudyCondition.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"--where {text!r} 无效：{_metric_error(exc, data['field'])}") from exc


@app.command()
def trend(
    universe: Annotated[TrendUniverse | None, typer.Option("--universe", help="明确范围：all / personal / codes")] = None,
    codes: Annotated[str | None, typer.Option("--codes", help="逗号分隔股票代码；即明确选择代码范围")] = None,
    from_result: Annotated[list[str] | None, typer.Option("--from-result", help="仅取前次 trend JSON 的命中代码，- 表示标准输入。不继承日期或条件")] = None,
    board: Annotated[list[str] | None, typer.Option("--board", help="限定板块：main 主板、chinext 创业板、star 科创板、bse 北交所。逗号分隔或重复传入")] = None,
    industry: Annotated[list[str] | None, typer.Option("--industry", help="在所选范围内按行业过滤，可重复")] = None,
    as_of: Annotated[str | None, typer.Option("--as-of", help="完整收盘日 YYYY-MM-DD，默认最近收盘")] = None,
    compare_to: Annotated[str | None, typer.Option("--compare-to", help="对照 previous_session 或更早交易日 YYYY-MM-DD；不保存运行记录")] = None,
    where: Annotated[list[str] | None, typer.Option("--where", help="字段[:窗口[:第二参数]]:比较:数值。可重复，例如 up_days:gte:2、return_pct:20:gt:0、ma_spread_pct:5:10:gt:0")] = None,
    show: Annotated[list[str] | None, typer.Option("--show", help="字段[:窗口[:第二参数]]。只展示不筛除，缺值保留。可重复或逗号分隔，例如 free_turnover_rate、turnover_sum_pct:5、ma_change_pct:20:5")] = None,
    exclude_st: Annotated[bool, typer.Option("--exclude-st", help="按当前上市简称排除 ST、*ST 与退市标记，保留排除数")] = False,
    sync: Annotated[bool, typer.Option("--sync", help="先补本次条件和展示列所需的日线、市值、换手率或市场事件数据")] = False,
    up_days: Annotated[int | None, typer.Option("--up-days", min=1, help="连续收盘上涨天数")] = None,
    down_days: Annotated[int | None, typer.Option("--down-days", min=1, help="连续收盘下跌天数")] = None,
    bull_days: Annotated[int | None, typer.Option("--bull-days", min=1, help="连续阳线天数：收盘高于开盘")] = None,
    bear_days: Annotated[int | None, typer.Option("--bear-days", min=1, help="连续阴线天数：收盘低于开盘")] = None,
    joint_up_days: Annotated[int | None, typer.Option("--joint-up-days", min=1, help="连续收阳且收盘上涨天数")] = None,
    previous_down_days: Annotated[int | None, typer.Option("--previous-down-days", min=1, help="当前上涨段紧邻的前一段下跌天数")] = None,
    previous_up_days: Annotated[int | None, typer.Option("--previous-up-days", min=1, help="当前下跌段紧邻的前一段上涨天数")] = None,
    rising_days: Annotated[int | None, typer.Option("--rising-days", min=0, help="最近 --window 个市场日中的上涨天数")] = None,
    falling_days: Annotated[int | None, typer.Option("--falling-days", min=0, help="最近 --window 个市场日中的下跌天数")] = None,
    bull_count: Annotated[int | None, typer.Option("--bull-count", min=0, help="最近 --window 根 K 线中的阳线数量")] = None,
    bear_count: Annotated[int | None, typer.Option("--bear-count", min=0, help="最近 --window 根 K 线中的阴线数量")] = None,
    bull_excess: Annotated[int | None, typer.Option("--bull-excess", help="阳线数减阴线数严格大于此值；0 表示阳多于阴")] = None,
    return_above: Annotated[float | None, typer.Option("--return-above", help="--window 日区间涨跌幅严格大于此百分数")] = None,
    return_below: Annotated[float | None, typer.Option("--return-below", help="--window 日区间涨跌幅严格小于此百分数")] = None,
    slope_above: Annotated[float | None, typer.Option("--slope-above", help="趋势斜率严格大于此值，单位 %/交易日")] = None,
    slope_below: Annotated[float | None, typer.Option("--slope-below", help="趋势斜率严格小于此值，单位 %/交易日")] = None,
    efficiency_min: Annotated[float | None, typer.Option("--efficiency-min", min=0, max=1, help="趋势效率下限，0–1；只描述路径直接程度")] = None,
    swing: Annotated[SwingStructure | None, typer.Option("--swing", help="波段结构：up 高低点抬高 / down 降低 / mixed 混合")] = None,
    reversal_pct: Annotated[float, typer.Option("--reversal-pct", help="收盘反向移动达到此百分比才确认波段转折，须大于 0 且小于 100")] = 5,
    window: Annotated[int | None, typer.Option("--window", min=2, max=360, help="区间、趋势因子及波段的市场交易日窗口")] = None,
    comparison: Annotated[TrendComparison, typer.Option("--comparison", help="天数比较：gte 至少 / eq 恰好 / lte 最多，连续段的最多限定 1–N 天")] = TrendComparison.gte,
    like: Annotated[str | None, typer.Option("--like", help="形态参照股票代码")] = None,
    reference_date: Annotated[str | None, typer.Option("--reference-date", help="形态参照截止日 YYYY-MM-DD")] = None,
    shape_window: Annotated[int | None, typer.Option("--shape-window", min=2, max=360)] = None,
    shape_distance: Annotated[float | None, typer.Option("--shape-distance", min=0, help="形态RMS距离上限，单位百分点")] = None,
    browse: Annotated[bool, typer.Option("--browse", help="明确选择无条件浏览股票范围")] = False,
    save: Annotated[str | None, typer.Option("--save", help="以指定名称保存本次条件，不运行历史研究")] = None,
    summary: Annotated[bool, typer.Option("--summary", help="直接输出精简 JSON，含命中代码、连续段、指定指标与缺口统计")] = False,
    counts_only: Annotated[bool, typer.Option("--counts-only", help="只输出覆盖、缺口和对照计数等 JSON，不含名单，优先于 --summary")] = False,
    format: Annotated[TrendFormat, typer.Option("--format")] = TrendFormat.terminal,
) -> None:
    """筛选日线趋势，按需展示指定列，用 --summary 输出精简 JSON。

    kan trend --universe all --board main,chinext --up-days 2 --show turnover_rate --counts-only

    大范围先看计数。需要复筛时改用 --summary 保存命中代码，计数结果不能用作 --from-result。

    kan trend --from-result result.json --where market_cap_yi:gt:100 --show turnover_sum_pct:5 --summary

    kan trend --codes 600519 --where ma_spread_pct:5:10:gt:0 --show ma_change_pct:20:5 --summary

    上例筛选 5 日均线高于 10 日均线的股票，并展示 20 日均线相对 5 个交易日前的变化。
    运行 kan study catalog 查看各指标的第二参数含义。

    --up-days 2 --comparison lte 限定连续上涨 1–2 天。
    --where up_days:lte:2 按字面比较，包含 0 天，MCP 条件也按字面比较。
    平盘或缺行会中断连续段。复筛仅继承命中代码，固定日期需再传 --as-of。
    """
    try:
        if from_result and (len(from_result) != 1 or universe is not None or codes is not None):
            raise ValueError("--from-result 只能指定一次，不能与 --universe 或 --codes 同时使用")
        if universe is None and codes is None and not from_result:
            raise ValueError("请明确 --universe all/personal、--codes 或 --from-result")
        if codes is not None and universe not in (None, TrendUniverse.codes):
            raise ValueError("--codes 不能与全市场或个人池同时使用")
        chosen = universe or TrendUniverse.codes
        try:
            boards = TypeAdapter(list[ListingBoard]).validate_python(_option_items(board))
        except ValidationError as exc:
            raise ValueError("--board 仅支持 main、chinext、star、bse") from exc
        columns = [_show_column(item) for item in _option_items(show)]
        fields: list[tuple[StudyField, int | None]] = [
            ("up_days", up_days), ("down_days", down_days), ("bull_days", bull_days),
            ("bear_days", bear_days), ("joint_up_days", joint_up_days),
            ("previous_down_days", previous_down_days), ("previous_up_days", previous_up_days),
            ("rising_days", rising_days), ("falling_days", falling_days),
            ("bull_count", bull_count), ("bear_count", bear_count),
        ]
        counted = {"rising_days", "falling_days", "bull_count", "bear_count"}
        conditions = []
        for field, value in fields:
            if value is None:
                continue
            condition_window = window if field in counted else None
            if condition_window is not None and value > condition_window:
                raise ValueError("区间计数不能超过 --window")
            conditions.append(StudyCondition(field=field, operator=comparison.value, value=value, window=condition_window))
            if comparison is TrendComparison.lte and field not in counted:
                conditions.append(StudyCondition(field=field, operator="gt", value=0, window=condition_window))
        for factor, relation, threshold in (
            ("candle_balance", "gt", bull_excess),
            ("return_pct", "gt", return_above), ("return_pct", "lt", return_below),
            ("trend_slope", "gt", slope_above), ("trend_slope", "lt", slope_below),
            ("trend_efficiency", "gte", efficiency_min),
        ):
            if threshold is not None:
                conditions.append(StudyCondition.model_validate({"field": factor, "operator": relation, "value": threshold, "window": window}))
        if swing is not None:
            conditions.append(StudyCondition(field="swing_structure", operator="eq", value={"up": 1, "down": -1, "mixed": 0}[swing], window=window))
        if window is not None and not any(c.window is not None for c in conditions):
            raise ValueError("--window 需要配合区间计数、涨幅、趋势因子或 --swing")
        conditions.extend(_where_condition(item) for item in where or [])
        reference = None
        if any(value is not None for value in (like, reference_date, shape_window, shape_distance)):
            if like is None or reference_date is None or shape_window is None or shape_distance is None:
                raise ValueError("形态筛选需同时填写 --like / --reference-date / --shape-window / --shape-distance")
            reference = StudyReference(symbol=like, as_of=date.fromisoformat(reference_date))
            conditions.append(StudyCondition(field="shape_distance", operator="lte", value=shape_distance, window=shape_window))
        if not conditions and not browse and not columns:
            raise ValueError("请填写条件及阈值；无条件查看请加 --browse 或指定 --show 展示列")
        selected_codes = _codes_from_result(from_result[0]) if from_result else (codes.split(",") if codes else [])
        query = TrendSearchQuery(
            universe=chosen.value, codes=selected_codes, industries=industry or [], boards=boards,
            columns=columns,
            as_of=date.fromisoformat(as_of) if as_of else None, conditions=conditions, reference=reference,
            compare_to="previous_session" if compare_to == "previous_session" else date.fromisoformat(compare_to) if compare_to else None,
            swing_reversal_pct=reversal_pct, exclude_st=exclude_st,
        )
        if sync:
            from kan.service.trend_search import sync_trend_history

            sync_trend_history(query)
        result = search_trends(query)
        if save:
            save_trend_search(save, query)
        if summary or counts_only or format is TrendFormat.json:
            output = summarize_trends(result, counts_only=counts_only) if summary or counts_only else result
            typer.echo(output.model_dump_json())
            return
        from rich.console import Console
        from rich.table import Table

        console = Console()
        field_labels = {str(item["field"]): item for item in FIELD_CATALOG}

        def metric_label(column: StudyColumn) -> str:
            return column.label(str(field_labels[column.field]["label"]))

        def metric_value(column: StudyColumn, value: float | None) -> str:
            return factor_value(column.field, value, str(field_labels[column.field]["unit"]))

        coverage = result.coverage
        console.print(f"趋势筛选 · {result.as_of} · 匹配 {coverage.matched}/{coverage.total} · 可判断 {coverage.evaluated} · 资料不足 {coverage.missing}")
        if query.exclude_st:
            console.print(f"按当前上市简称排除 {coverage.excluded_st} 只 ST 或退市标记股票，排除前范围 {coverage.total + coverage.excluded_st} 只。")
        if query.conditions:
            console.print(" AND ".join(
                f"{metric_label(item)} {item.operator} {metric_value(item, item.value)}"
                for item in query.conditions
            ))
        if query.boards:
            console.print("限定板块 · " + " / ".join(query.boards))
        displayed = {item.key: item for item in (*query.conditions, *query.columns)}
        if any(c.field.startswith("swing_") for c in displayed.values()):
            console.print(f"波段口径：收盘反向幅度 {query.swing_reversal_pct:g}% · 仅用截止日已确认转折 · 最近一段尚未完成")
        wave_window = next((c.window for c in query.conditions if c.field.startswith("swing_")), None)
        directions = {"up": "上涨", "down": "下跌", "flat": "平盘"}
        table = Table("代码", "名称", "行业", "收盘", "指标实际值", "波段阶段" if wave_window else "当前连续段")
        for row in result.rows:
            actual = " · ".join(
                f"{metric_label(item)}="
                f"{'≥' if key in row.lower_bounds else ''}{metric_value(item, row.values[key])}"
                for key, item in displayed.items()
            )
            segment = row.current_segment
            if wave_window:
                span = swing_phase(row.values, wave_window)
            elif segment is None:
                span = "缺前收"
            elif segment.direction == "flat":
                span = "平盘"
            else:
                bound = "至少" if segment.bound == "at_least" else ""
                span = f"{directions[segment.direction]} {bound}{segment.days} 天 · {segment.return_pct:+.2f}%"
            table.add_row(row.symbol, row.name, row.industry or "未分类", f"{row.close:.2f}", actual, span)
        console.print(table)
        if result.comparison:
            changes = result.comparison
            counts = changes.coverage
            console.print(f"对照 {changes.as_of} → {result.as_of} · 新出现 {counts.entered} · 持续匹配 {counts.continued} · 已退出 {counts.exited} · 无法确认 {counts.uncertain}")
            change_table = Table("代码", "名称", "变化", "对照日", "当前日")
            labels = {"entered": "新出现", "exited": "已退出", "uncertain": "无法确认"}
            for item in changes.rows:
                if item.status == "continued":
                    continue
                descriptions = []
                for state in (item.previous, item.current):
                    descriptions.append(state.reason or " · ".join(
                        f"{metric_label(check.condition)}={'≥' if check.bound == 'at_least' else ''}"
                        f"{metric_value(check.condition, check.actual)}"
                        for check in state.conditions
                    ) or "符合")
                change_table.add_row(item.symbol, item.name, labels[item.status], *descriptions)
            if change_table.row_count:
                console.print(change_table)
            if counts.excluded:
                console.print(f"{counts.excluded} 只参照自身窗口不参与变化判断。")
        for warning in result.warnings:
            console.print(warning)
        if result.common_data_date and result.common_data_date < result.as_of:
            console.print(f"{result.common_data_count} 只可用缓存截至 {result.common_data_date}；可显式 --as-of {result.common_data_date} 或更新数据。")
    except (OSError, ValueError, RuntimeError) as exc:
        from kan.infra.log import redact_text

        message = redact_text(str(exc))
        if summary or counts_only or format is TrendFormat.json:
            typer.echo(json.dumps({"error": {"message": message}}, ensure_ascii=False))
        else:
            typer.echo(message, err=True)
        raise typer.Exit(1) from exc
