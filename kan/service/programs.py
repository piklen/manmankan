"""可编程日线研究。所有入口复用同一份定义、交易日历和样本规则。"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from kan.core.event_paths import PathOptions
from kan.core.event_samples import sample_mask
from kan.core.formulas import BARS, FUNCTIONS, Plan, compile_program, evaluate_program
from kan.domain.market_study import StudyColumn
from kan.domain.programs import (
    FrozenScope,
    ProgramExample,
    ProgramPlan,
    ProgramRequest,
    ProgramResult,
    ProgramRow,
    ProgramStats,
    ProgramSummary,
    ProgramTemplate,
    ResearchProgram,
    SourcePlan,
)
from kan.service import market_study as study
from kan.service.program_report import ProgramPanel
from kan.service.trend_search import _trend_scope

__all__ = [
    "ProgramExample", "ProgramPlan", "ProgramRequest", "ProgramResult", "ProgramSummary",
    "ResearchProgram", "freeze_program_scope", "plan_program", "program_catalog", "program_examples", "program_output", "run_program",
]


def program_examples() -> list[ProgramExample]:
    """示例只定义可变更的观察条件，不自动运行或写入个人池。"""
    return [
        ProgramExample(
            id="pullback", title="突破后缩量回落",
            description="收盘超过此前 20 日高点后，几天内出现均量下降、收盘回落？观察之后的回撤与收复。",
            program=ProgramTemplate(
                title="突破后缩量回落", lookback_days=60,
                metrics={
                    "gap": StudyColumn(field="prior_high_gap_pct", window=20),
                    "vol": StudyColumn(field="volume_mean_ratio", window=2, secondary=5),
                },
                rules={"breakout": "gap > 0", "pullback": "close < lag(close, 1) and vol < 1"},
                event="",
                paths=PathOptions(windows=[5, 10, 20], drawdown_pct=5, rise_pct=5, fall_pct=5),
            ),
        ),
        ProgramExample(
            id="peers", title="市场与行业对照",
            description="设置 20 日涨跌幅的百分位下限，核对同日涨跌幅高于行业中位数的情况。",
            program=ProgramTemplate(
                title="市场与行业对照", lookback_days=20,
                metrics={"change": StudyColumn(field="return_pct", window=20)},
                rules={"rank": "scope_percentile(change)", "spread": "industry_excess(change)"},
                event="", paths=PathOptions(windows=[5, 10]),
            ),
        ),
        ProgramExample(
            id="index", title="相对指数的变化",
            description="核对个股与沪深 300 的 5 日涨跌幅之差何时上穿指定值。首次使用需同步指数。",
            program=ProgramTemplate(
                title="相对指数的变化", lookback_days=20, benchmark="000300.SH",
                metrics={"change": StudyColumn(field="return_pct", window=5)},
                rules={"base": "index_return(5)", "spread": "change - base"},
                event="", paths=PathOptions(windows=[1, 5]),
            ),
        ),
    ]


def program_catalog() -> dict[str, Any]:
    return {
        "schema": ResearchProgram.model_json_schema(),
        "bars": sorted(BARS),
        "functions": FUNCTIONS,
        "operators": ["+", "-", "*", "/", ">", ">=", "<", "<=", "==", "!=", "and", "or", "not"],
        "notes": [
            "示例的 event 留空。按明确问题填写事件条件后再校验或运行。",
            "指标定义见 kan schema --section metrics，形态距离仅用于形态搜索。",
            "窗口 n 为 1–360 日的整数常量，缺数据或除数为零记为未知。同日对照读取 peer_counts 核对有效分母。",
            "first 只采前日明确未满足、今日满足的事件。当前匹配独立于历史取样。",
            "analysis.compare 独立采样，breakdown 对主事件分组，common_windows 按所有窗口完整的共同样本重算。",
            "analysis.explain 核查指定股票，sample_dates 只限制入样日期。传入 benchmark 还可统计事件之后相对指数或 ETF 的超额变化。",
            "freeze_scope 记录本机筛选前的研究范围、名称与行业，可改公式和日期。使用固定范围时仍按需读取价格与事件。",
            "默认读取本地数据。显式同步会使用已配置的数据源。仅供研究，不构成投资建议。",
        ],
        "examples": [item.model_dump(mode="json", exclude_defaults=True) for item in program_examples()],
    }


def program_output(
    result: ProgramResult, *, summary: bool = False, counts_only: bool = False,
) -> dict[str, Any]:
    if not (summary or counts_only):
        output = result.model_dump(mode="json")
    else:
        output = result.model_dump(mode="json", include=set(ProgramStats.model_fields))
    if counts_only and output.get("analysis"):
        output["analysis"].pop("explanations", None)
        for comparison in output["analysis"]["comparisons"]:
            comparison.pop("matched_codes", None)
    if not counts_only:
        output["matched_codes"] = [item.symbol for item in result.current]
    return output


def _load_panel(
    program: ResearchProgram, members: list[tuple[str, str]], days: list[dt.date], points: list[dt.date],
) -> dict[str, np.ndarray]:
    columns = list(program.metrics.values())
    codes = [code for code, _ in members]
    reader = study.with_market_metrics(
        study.cached_history_reader(codes, days), [(c.field, c.window) for c in columns], days, points,
    )
    panel = {key: np.full((len(codes), len(points)), np.nan) for key in [*BARS, *program.metrics]}
    for i, (symbol, name) in enumerate(members):
        if program.exclude_st and (not name.strip() or name == symbol):
            continue
        try:
            frame = reader(symbol)
        except study.CachedHistoryUnavailableError:
            continue
        for key in BARS:
            vector = frame[key].to_numpy(dtype=float)[-len(points):]
            panel[key][i, -len(vector):] = vector
        if columns:
            metrics, exact = study.calculate_metrics(
                frame, [c.spec for c in columns], swing_reversal_pct=program.swing_reversal_pct, swing_points=points[-len(frame):],
            )
            for alias, col in program.metrics.items():
                # 连续段只有下界时，不能参与等式、排名或算术。
                data = metrics[col.key].to_numpy(dtype=float)[-len(points):]
                known = exact[col.key].to_numpy(dtype=bool)[-len(points):]
                panel[alias][i, -len(data):] = np.where(known, data, np.nan)
    return panel


@dataclass(frozen=True)
class _Schedule:
    plan: Plan
    points: list[dt.date]
    days: list[dt.date]
    eligible: np.ndarray
    bars: int
    benchmark_positions: list[int]

    @property
    def benchmark_days(self) -> list[dt.date]:
        return [self.points[i] for i in self.benchmark_positions]


def _schedule(program: ResearchProgram, *, sync: bool) -> _Schedule:
    """预检和执行共享交易日切片，公式预热发生在指标窗口之后。"""
    plan = compile_program(program.metrics, program.rules, program.event, program.benchmark)
    calendar, cutoff = study.resolve_market_calendar(program.as_of, cache_only=not sync)
    sessions = [day for day in calendar if day <= cutoff]
    columns = list(program.metrics.values())
    bars = max((c.history_bars for c in columns), default=1)
    if any(c.field.endswith("_days") and c.window is None for c in columns):
        bars = max(bars, 180)
    points = sessions[-(program.lookback_days + plan.history + int(program.sample_policy == "first")):]
    eligible = sample_mask(program, points)
    days = sessions[-(len(points) + bars - 1):]
    # 只用于路径的基准无需股票公式的预热期，也不为未到期窗口请求数据。
    wanted = np.full(len(points), plan.uses_index, dtype=bool)
    if program.benchmark and program.paths and not plan.uses_index:
        for i in np.flatnonzero(eligible):
            span = max((n for n in program.paths.windows if i + n < len(points)), default=0)
            if span:
                wanted[i:i + span + 1] = True
    return _Schedule(plan, points, days, eligible, bars, np.flatnonzero(wanted).tolist())


def freeze_program_scope(program: ResearchProgram) -> ResearchProgram:
    """仅在明确请求时把本机成员资料写进程序，不读取或保存行情。"""
    if program.frozen_scope:
        raise ValueError("股票范围已固定，请先解除固定再重新生成")
    schedule = _schedule(program, sync=False)
    members, mapping, _, excluded = _trend_scope(program)
    if not members:
        raise ValueError("股票范围为空，无法固定，请检查股票池和范围条件")
    frozen = FrozenScope(
        captured_at=dt.datetime.now().astimezone(),
        selection=program.member_selection(),
        members={code: (name, mapping.get(code)) for code, name in sorted(members)},
        excluded_st=excluded,
    )
    return program.model_copy(update={"as_of": schedule.points[-1], "frozen_scope": frozen})


def plan_program(program: ResearchProgram) -> ProgramPlan:
    """仅核对各来源所需的市场截面，缺截面与某个成员当日停牌分开处理。"""
    from kan.data import market_events, ohlc_history
    from kan.data.index_history import benchmark_series
    from kan.data.metrics import cached_market_metrics

    schedule = _schedule(program, sync=False)
    points, days = schedule.points, schedule.days
    sources: list[SourcePlan] = []

    def add(name: str, dates: list[dt.date], missing: list[dt.date]) -> None:
        if dates:
            sources.append(SourcePlan(
                source=name, first_date=dates[0], last_date=dates[-1], sessions=len(dates), missing_dates=missing,
            ))

    add("daily+adj_factor", days, [
        day for day in days if not ohlc_history._facts_path(day.strftime("%Y%m%d")).is_file()
    ])
    required = study._market_metric_days([(c.field, c.window) for c in program.metrics.values()], days, points)
    basic = [day for day, columns in required.items() if columns - study._EVENT_COLUMNS]
    missing = []
    for day in basic:
        columns = required[day] - study._EVENT_COLUMNS
        _, complete = cached_market_metrics(day, columns)
        if not complete:
            missing.append(day)
    add("daily_basic", basic, missing)
    for column, api in market_events._SOURCES.items():
        dates = [day for day, columns in required.items() if column in columns]
        add(api, dates, [day for day in dates if not market_events._path(api, day.strftime("%Y%m%d")).is_file()])
    if program.benchmark and schedule.benchmark_positions:
        benchmark_days = schedule.benchmark_days
        for api, prices in benchmark_series(program.benchmark, benchmark_days).items():
            add(f"{api}/{program.benchmark.removeprefix('ETF:')}", benchmark_days, [
                benchmark_days[i] for i in np.flatnonzero(~np.isfinite(prices))
            ])
    return ProgramPlan(
        as_of=points[-1], first_date=points[np.flatnonzero(schedule.eligible)[0]],
        sample_days=int(schedule.eligible.sum()), formula_history=schedule.plan.history, metric_bars=schedule.bars,
        sources=sources, notes=[
            "仅预检本机截面。日线与事件按文件检查，换手与市值核查所需列，基准逐日核查所需序列。逐股数据有效性以运行覆盖为准。",
            "缺少全市场日线截面时仍可能有单股缓存。同步会按需补缺，名单与行业归属另行核对。",
        ],
    )


def run_program(
    program: ResearchProgram, *, sync: bool = False, on_event: Callable[[ProgramRow], None] | None = None,
) -> ProgramResult:
    """只在显式同步时获取数据。截断至 as_of 后分别计算逐日条件、历史取样和后续路径。"""
    from kan.data.index_history import benchmark_closes
    from kan.data.ohlc_history import fetch_missing_facts

    schedule = _schedule(program, sync=sync)
    plan, points, days = schedule.plan, schedule.points, schedule.days
    columns = list(program.metrics.values())
    if sync:
        fetch_missing_facts(days)
        study.sync_market_metrics([(c.field, c.window) for c in columns], days, points)
    if frozen := program.frozen_scope:
        members = sorted((code, entry[0]) for code, entry in frozen.members.items())
        industries = [frozen.members[code][1] for code, _ in members]
        excluded = frozen.excluded_st
        basis = "按固定范围中的股票、名称及行业回看历史，行情和事件仍取本次资料"
    else:
        if sync and (program.universe == "all" or program.exclude_st or program.industries or plan.uses_industry):
            study.refresh_market_directory()
        members, mapping, _, excluded = _trend_scope(program)
        members.sort()
        industries = [mapping.get(code) for code, _ in members]
        basis = "按当前股票范围、名称及行业回看历史"
    index = None
    if program.benchmark and schedule.benchmark_positions:
        index = np.full(len(points), np.nan)
        index[schedule.benchmark_positions] = benchmark_closes(program.benchmark, schedule.benchmark_days, sync=sync)
    values, matches, counts = evaluate_program(plan, _load_panel(program, members, days, points), industries, index)
    warnings = [f"{basis}，存在存续偏差。统计仅供研究，不构成投资建议。"]
    if not members:
        warnings.append("所选范围没有成员，请核对股票池和行业。")
    if index is not None and not np.isfinite(index[schedule.benchmark_positions]).all():
        warnings.append("基准行情不完整，请启用同步并核对基准代码与数据权限。")
    if program.exclude_st and any(not name.strip() or name == code for code, name in members):
        warnings.append("缺少当前上市简称的股票无法核对 ST 或退市标记，按未知处理。")
    if plan.uses_industry and not all(industries):
        warnings.append("缺少行业归属的股票不参与行业对照。")
    if any(c.field.endswith("_days") and c.window is None for c in columns):
        warnings.append("仅能确定下界的连续段按未知处理。")
    panel = ProgramPanel(
        program=program, members=members, industries=industries, excluded=excluded, points=points,
        eligible=schedule.eligible, values=values, booleans={k for k, v in plan.rules.items() if v.boolean},
        counts=counts, index=index,
    )
    return panel.report(matches, warnings, on_event)
