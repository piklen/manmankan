"""可编程日线研究。所有入口复用同一份定义、交易日历和样本规则。"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from kan.core.event_paths import PathOptions
from kan.core.event_samples import sample_mask
from kan.core.execution import build_execution
from kan.core.formulas import BARS, FUNCTIONS, Plan, evaluate_program
from kan.core.trials import sensitivity
from kan.data.historical_scope import plan_historical_scope, resolve_historical_scope
from kan.data.market_context import load_market, market_history, market_plan
from kan.data.research_inputs import input_history, input_plan, load_inputs
from kan.domain.market_study import StudyColumn, StudyModel
from kan.domain.programs import (
    FrozenScope,
    ProgramExample,
    ProgramPlan,
    ProgramRequest,
    ProgramResult,
    ProgramRow,
    ProgramSummary,
    ProgramTemplate,
    ResearchProgram,
    SourcePlan,
)
from kan.domain.research_inputs import ChipObservation, PeriodInput
from kan.service import market_study as study
from kan.service.audit_capture import AuditCapture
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
            id="audit", title="条件贡献与反例",
            description="填写基础事件，观察追加条件保留和剔除了哪些股票日，并逐例核对后续变化。",
            program=ProgramTemplate.model_validate({
                "title": "条件贡献与反例", "lookback_days": 20, "sample_policy": "every",
                "metrics": {"日变化": {"field": "change_pct"}},
                "rules": {"收涨": "日变化 > 0", "量增加": "volume > lag(volume, 1)"},
                "event": "", "paths": {"windows": [3]},
                "analysis": {"only": True, "audit": {
                    "rules": ["收涨", "量增加"], "pairs": True, "trace": {"status": "removed", "window": 3},
                }},
            }),
        ),
        ProgramExample(
            id="profiles", title="走势与同行",
            description="查看截止日的同业位置、动能变化、行业扩散和回撤。展示名单可以单独指定。",
            program=ProgramTemplate.model_validate({
                "title": "走势与同行", "lookback_days": 1, "sample_policy": "every", "event": "",
                "analysis": {"only": True, "profiles": {"windows": [5, 20], "industries": True}},
            }),
        ),
        ProgramExample(
            id="factors", title="因子跨期验证",
            description="按日对比两段历史涨跌与后续变化的关系。可另设验证日期，核对分组和相关性。",
            program=ProgramTemplate.model_validate({
                "title": "因子跨期验证", "lookback_days": 20, "sample_policy": "every", "event": "",
                "metrics": {"短期": {"field": "return_pct", "window": 5}, "中期": {"field": "return_pct", "window": 20}},
                "paths": {"windows": [3, 5]},
                "analysis": {"only": True, "factors": {"fields": ["短期", "中期"], "pairs": True}},
            }),
        ),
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
        ProgramExample(
            id="regime", title="市场环境与参数实验",
            description="在逐日还原的范围中，比较两个均量窗口。用放量和上涨占比写事件条件。",
            program=ProgramTemplate.model_validate({
                "title": "市场环境与参数实验", "historical_scope": {}, "lookback_days": 30,
                "market": {"上涨占比": {"field": "advance_pct"},
                           "指数位置": {"field": "ma_gap_pct", "benchmark": "000300.SH", "window": 20}},
                "sweep": {"axes": {"天数": [5, 10]}},
                "rules": {"放量": "volume > mean(volume, 天数)"},
                "event": "", "analysis": {"breakdown": {"metric": "指数位置", "cuts": [0]}},
                "paths": {"windows": [3, 5]},
            }),
        ),
        ProgramExample(
            id="disclosure", title="财报、估值与资金",
            description="选择研究代码，用公告后可见的净利同比、市盈率与资金净额，对照当日量价。",
            program=ProgramTemplate.model_validate({
                "title": "财报、估值与资金", "lookback_days": 10, "universe": "codes", "codes": ["000001"],
                "inputs": {"净利同比": {"kind": "finance", "field": "netprofit_yoy"},
                           "市盈率": {"kind": "valuation", "field": "pe_ttm"},
                           "资金净额": {"kind": "moneyflow", "field": "net_amount"}},
                "event": "", "paths": {"windows": [3, 5]},
            }),
        ),
        ProgramExample(
            id="intraday", title="开盘半小时与上周表现",
            description="用完整的 5 分钟柱核对开盘半小时的变化，再与日线和已结束的上周比较。",
            program=ProgramTemplate.model_validate({
                "title": "开盘半小时与上周表现", "lookback_days": 5, "universe": "codes", "codes": ["000001"],
                "inputs": {"早盘变化": {"kind": "minute", "field": "return_pct", "start": "09:30", "end": "10:00"},
                           "上周涨幅": {"kind": "period", "period": "week", "field": "return_pct"}},
                "sample_policy": "every", "event": "", "paths": {"windows": [2, 3]},
            }),
        ),
    ]


def program_catalog() -> dict[str, Any]:
    return {
        "schema": ResearchProgram.model_json_schema(),
        "bars": sorted(BARS),
        "functions": FUNCTIONS,
        "operators": ["+", "-", "*", "/", ">", ">=", "<", "<=", "==", "!=", "and", "or", "not"],
        "research": {
            "note": "可选。用 question、revision、counterevidence、sources 记录假设、实验版本、反证条件和资料出处。完整结果可交给 kan replay。",
            "analysis.segments": "按命名布尔步骤或带生效期的成员名册核对风格、题材或产业链各环节的相对变化、扩散和重叠。",
            "analysis.only": "只做专项和截止日核对，跳过主事件的逐事件路径与汇总。大样本可结合 report 只取一项。",
            "analysis.audit": "在主事件样本中核对 1–32 个命名布尔步骤。支持单项、依次加入、其余项已成立、成对重叠与逐例追溯。",
            "analysis.profiles": "对比截止日的价格路径、量与波段、同行位置和行业扩散。展示名单不改变比较范围。",
            "analysis.factors": "一次传入多个数值变量，按日算分组、IC、秩相关及验证期稳定性。需 paths.windows。",
            "analysis.similar": "按参照股票过去的价格、相对量和可选数值特征搜索同日或较早的案例，后续变化不参与距离。",
            "historical_scope": "传 {} 逐日还原上市、退市、简称和申万行业；periods 可导入完整名册。与 frozen_scope 互斥。",
            "market": "命名全市场 advance_pct、decline_pct、median_pct、amount_yi、valid_count，或配 benchmark 和 window 取 return_pct、ma_gap_pct、drawdown_pct、volatility_pct。",
            "inputs": "命名 finance、valuation、moneyflow、chip（盘后筹码下一交易日可见）、period（week/month）、minute、series 自带数值输入。财报从公告日后可见，分钟按结束时刻对齐，事件在收盘后判断。",
            "sweep": "axes 指定参数名和数值列表，可用于公式阈值或窗口，最多 64 个组合。validation_start 用交易日，跨界路径不计入前后期。第一组对应主结果。",
            "execution": "需 paths.windows 与 shares、max_participation_pct、commission_bps、min_commission、stamp_tax_bps、slippage_bps。transfer_bps 可选。exit_at 默认 close 到 D+N 收盘，next_open 到 D+N+1 开盘。阻断、未到期与缺口单列。",
        },
        "notes": [
            "示例的 event 留空。按明确问题填写事件条件后再校验或运行。",
            "使用 kan program --schema --report audit 或 MCP kan_program(catalog='audit') 单独读取专项输入定义。trace 为 audit 的子项。",
            "已有趋势条件可先用 kan program --from-trend audit 或 kan_trend_program 转为可编辑的研究程序。",
            "指标定义见 kan schema --section metrics，形态距离仅用于形态搜索。",
            "窗口 n 为 1–360 日的整数常量，缺数据或除数为零记为未知。同日对照读取 peer_counts 核对有效分母。",
            "first 只采前日明确未满足、今日满足的事件。当前匹配独立于历史取样。",
            "analysis.timeline 逐日核对主条件的命中、可判断数、名单变化和实际入样数。完整输出包含每天各组代码。",
            "analysis.compare 独立采样，breakdown 对主事件分组，common_windows 按所有窗口完整的共同样本重算。",
            "analysis.explain 核查指定股票，sample_dates 只限制入样日期。传入 benchmark 还可统计事件之后相对指数或 ETF 的超额变化。",
            "freeze_scope 记录本机筛选前的研究范围、名称与行业，可改公式和日期。使用固定范围时仍按需读取价格与事件。",
            "默认读取本地数据。显式同步会使用已配置的数据源。仅供研究，不构成投资建议。",
        ],
        "examples": [item.model_dump(mode="json", exclude_defaults=True) for item in program_examples()],
    }


ProgramSection = Literal["analysis", "audit", "trace", "profiles", "factors", "timeline", "similar", "segments"]


def report_schema(report: ProgramSection) -> dict[str, Any]:
    """仅返回一个分支的输入约束，不把整个程序定义放进上下文。"""
    from kan.domain.condition_audit import AuditTraceQuery, ConditionAudit
    from kan.domain.factor_study import FactorOptions
    from kan.domain.profiles import ProfileOptions
    from kan.domain.programs import ProgramAnalysis
    from kan.domain.segments import SegmentOptions
    from kan.domain.similar import SimilarOptions

    if report == "timeline":
        return {"type": "boolean", "default": False, "description": "analysis.timeline 开启逐日变化"}
    models: dict[str, type[StudyModel]] = {
        "analysis": ProgramAnalysis, "audit": ConditionAudit, "trace": AuditTraceQuery, "profiles": ProfileOptions,
        "segments": SegmentOptions, "factors": FactorOptions, "similar": SimilarOptions,
    }
    return models[report].model_json_schema()


def check_section(program: ResearchProgram, report: ProgramSection | None, counts_only: bool) -> None:
    """在补数和计算前拒绝不可能返回的切片。"""
    if report is None:
        return
    options = program.analysis
    if report == "trace":
        if counts_only:
            raise ValueError("逐股追溯不能与仅计数同时使用")
        if not options or not options.audit or not options.audit.trace:
            raise ValueError(
                '未指定追溯明细。可动态追问时给 kan_replay 传 run_id 和 trace={"status":"removed","limit":5}。'
                '否则请在原程序设置 analysis.audit.trace 后运行。'
            )
    elif not options or (report != "analysis" and not getattr(options, report, None)):
        raise ValueError(f"程序没有启用所选分析 · {report}")


def program_output(
    result: ProgramResult, *, summary: bool = False, counts_only: bool = False,
    report: ProgramSection | None = None,
) -> dict[str, Any]:
    """按请求直接序列化所需字段，大范围查询不展开逐股证据再丢弃。"""
    omit: dict[str, Any] = {}
    if summary or counts_only or report:
        omit.update(timeline_names=True, timeline={"__all__": {"codes"}}, factors={"daily"}, segments={"daily"})
    if counts_only:
        omit.update(
            explanations=True, comparisons={"__all__": {"matched_codes"}},
            profiles={"rows", "reference"}, audit={"trace"}, similar={"reference", "cases"},
        )
    if report:
        check_section(result.program, report, counts_only)
        include: dict[str, Any] = {"as_of": True, "first_date": True, "coverage": True, "warnings": True}
        if report == "analysis":
            include["analysis"] = True
        elif report == "trace":
            include["analysis"] = {"audit": {"trace"}}
        else:
            include["analysis"] = {report}
        if report == "audit":
            omit["audit"] = {"trace"}
        if report in ("factors", "segments") and not counts_only:
            omit.pop(report, None)
        return result.model_dump(mode="json", include=include, exclude={"analysis": omit}, exclude_none=False)
    output = result.model_dump(
        mode="json", include=set(ProgramSummary.model_fields) if summary or counts_only else None,
        exclude={"analysis": omit},
    )
    if not counts_only:
        output["matched_codes"] = [item.symbol for item in result.current]
    return output


def _load_panel(
    program: ResearchProgram, members: list[tuple[str, str]], days: list[dt.date], points: list[dt.date],
) -> tuple[dict[str, np.ndarray], np.ndarray | None]:
    columns = list(program.metrics.values())
    codes = [code for code, _ in members]
    factors = None
    if program.daily_factors:
        from kan.data.ohlc_history import CachedDailyHistory

        history = CachedDailyHistory(codes, days, daily_factors=True)
        factors = np.full((len(codes), len(points)), np.nan)

        def read_historical(code: str):
            frame = history.get(code)
            if frame is None:
                raise study.CachedHistoryUnavailableError("历史范围缺少该股日线截面")
            return study.prepare_history(frame, days, through_cutoff=True)

        read: Callable[[str], Any] = read_historical
    else:
        read = study.cached_history_reader(codes, days)
    reader = study.with_market_metrics(
        read, [(c.field, c.window) for c in columns], days, points,
    )
    panel = {key: np.full((len(codes), len(points)), np.nan) for key in [*BARS, *program.metrics]}
    for i, (symbol, name) in enumerate(members):
        if not program.historical_scope and program.exclude_st and (not name.strip() or name == symbol):
            continue
        try:
            frame = reader(symbol)
        except study.CachedHistoryUnavailableError:
            continue
        if factors is not None:
            factor = frame["adj_factor"].to_numpy(dtype=float)[-len(points):]
            factors[i, -len(factor):] = np.where(np.isfinite(factor) & (factor > 0), factor, np.nan)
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
    return panel, factors


def _signal_prices(program: ResearchProgram, values: dict[str, np.ndarray], factors: np.ndarray) -> None:
    """绝对价格条件按当天能见的原价判断；周月和均线先作同尺度运算再换回当天价格。"""
    prices = {"open", "high", "low", "close"}
    columns = prices | {name for name, col in program.metrics.items() if col.field == "ma_close"}
    columns.update(
        name for name, item in program.inputs.items()
        if isinstance(item, PeriodInput) and item.field in prices | {"ma_close"}
    )
    for key in columns:
        values[key] = np.round(values[key] / factors, 10)


@dataclass(frozen=True)
class _Schedule:
    trials: list[tuple[dict[str, int | float], Plan]]
    formula_history: int
    size: int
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
    trials = program.compiled_trials()
    plan = trials[0][1]
    history = max(trial.history for _, trial in trials)
    calendar, cutoff = study.resolve_market_calendar(program.as_of, cache_only=not sync)
    sessions = [day for day in calendar if day <= cutoff]
    columns = list(program.metrics.values())
    bars = max((c.history_bars for c in columns), default=1)
    if any(c.field.endswith("_days") and c.window is None for c in columns):
        bars = max(bars, 180)
    size = program.lookback_days + history + int(program.needs_previous_day)
    warmup = max(input_history(program), market_history(program.market))
    analysis = program.analysis
    profile_days = analysis.profiles.history + 1 if analysis and analysis.profiles else 0
    match_days = 0
    if analysis and analysis.similar:
        match_days = analysis.similar.window + (program.lookback_days if analysis.similar.mode == "history" else 1)
    segment_days = program.lookback_days + analysis.segments.history if analysis and analysis.segments else 0
    points = sessions[-max(size + warmup, profile_days, match_days, segment_days):]
    eligible = sample_mask(program, points)
    if analysis and analysis.audit:
        analysis.audit.check_dates(points[-program.lookback_days:])
    for split in (
        program.sweep.validation_start if program.sweep else None,
        analysis.factors.validation_start if analysis and analysis.factors else None,
    ):
        if split and (split not in points or split <= points[np.flatnonzero(eligible)[0]]
                      or split > points[np.flatnonzero(eligible)[-1]]):
            raise ValueError("验证起点必须为研究范围内的交易日，且前后都要有可入样日")
    days = sessions[-(len(points) + bars - 1):]
    # 只用于路径的基准无需股票公式的预热期，也不为未到期窗口请求数据。
    wanted = np.zeros(len(points), dtype=bool)
    wanted[-size:] = plan.uses_index
    if program.benchmark and program.paths and not plan.uses_index:
        for i in np.flatnonzero(eligible):
            span = max((n for n in program.paths.windows if i + n < len(points)), default=0)
            if span:
                wanted[i:i + span + 1] = True
    return _Schedule(trials, history, size, points, days, eligible, bars, np.flatnonzero(wanted).tolist())


def freeze_program_scope(program: ResearchProgram) -> ResearchProgram:
    """仅在明确请求时把本机成员资料写进程序，不读取或保存行情。"""
    if program.historical_scope:
        raise ValueError("历史名册逐日变化，不能同时固定范围")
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
    audit = ohlc_history.audit_facts(
        dates=[d.strftime("%Y%m%d") for d in days], symbols=program.codes if program.universe == "codes" else None,
    )
    if audit.breaks:
        sources.append(SourcePlan(
            source="daily+adj_factor/continuity", first_date=days[0], last_date=days[-1], sessions=len(days),
            missing_dates=sorted({dt.date.fromisoformat(td) for pair in audit.breaks for td in pair}),
        ))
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
    codes = None
    if program.historical_scope:
        scope_plan = plan_historical_scope(program, points)
        sources.extend(scope_plan)
        if program.inputs and not any(s.missing_dates for s in scope_plan):
            codes = resolve_historical_scope(program, points, sync=False).codes
    if program.execution:
        from kan.data.execution import execution_plan
        sources.extend(execution_plan(program, points))
    sources.extend(market_plan(program.market, points, schedule.size))
    inputs, notes = input_plan(program, points, days, history=schedule.formula_history, codes=codes)
    sources.extend(inputs)
    return ProgramPlan(
        as_of=points[-1], first_date=points[np.flatnonzero(schedule.eligible)[0]],
        sample_days=int(schedule.eligible.sum()), formula_history=schedule.formula_history, metric_bars=schedule.bars,
        combinations=len(schedule.trials), sources=sources, notes=[*notes,
            *([f"{audit.minor} 处相邻报价折算偏差超过舍入误差、未超过昨收的 0.1%，保留原值。"] if audit.minor else []),
            *([f"复权连续性未确认，{audit.message()}。请同步复查跨日价格和路径。"] if audit.breaks else []),
            "仅预检本机截面。日线核对相邻报价与复权连续性，事件按文件检查，换手与市值核查所需列，基准逐日核查所需序列。逐股数据有效性以运行覆盖为准。",
            "跨期研究需要每日原始行情截面与同日因子，个股历史文件无法替代。" if program.daily_factors else
            "缺少全市场日线截面时仍可能有单股缓存。同步会按需补缺，名单与行业归属另行核对。",
        ],
    )


def run_program(
    program: ResearchProgram, *, sync: bool = False, on_event: Callable[[ProgramRow], None] | None = None,
    capture: AuditCapture | None = None,
) -> ProgramResult:
    """只在显式同步时获取数据。截断至 as_of 后分别计算逐日条件、历史取样和后续路径。"""
    from kan.data.index_history import benchmark_closes
    from kan.data.ohlc_history import fetch_missing_facts

    if capture is not None:
        capture.snapshot = None
    if on_event and program.analysis_only:
        raise ValueError("导出历史事件需要关闭 analysis.only")
    schedule = _schedule(program, sync=sync)
    plan, points, days = schedule.trials[0][1], schedule.points, schedule.days
    columns = list(program.metrics.values())
    if sync:
        fetch_missing_facts(days, symbols=program.codes if program.universe == "codes" else None)
        study.sync_market_metrics([(c.field, c.window) for c in columns], days, points)
    history = None
    if program.historical_scope:
        history = resolve_historical_scope(program, points, sync=sync)
        members = [(code, str(history.names[i, -1])) for i, code in enumerate(history.codes)]
        industries = history.industries[:, -1].tolist()
        excluded = history.excluded_st
        basis = "逐日核对历史范围及行业，退出范围不会截断已入样的价格路径"
    elif frozen := program.frozen_scope:
        members = sorted((code, entry[0]) for code, entry in frozen.members.items())
        industries = [frozen.members[code][1] for code, _ in members]
        excluded = frozen.excluded_st
        basis = "按固定范围中的股票、名称及行业回看历史，行情和事件仍取本次资料，存在存续偏差"
    else:
        if sync and (program.universe == "all" or program.exclude_st or program.industries or plan.uses_industry or program.needs_industry):
            study.refresh_market_directory()
        members, mapping, _, excluded = _trend_scope(program)
        members.sort()
        industries = [mapping.get(code) for code, _ in members]
        basis = "按当前股票范围、名称及行业回看历史，存在存续偏差"
    index = None
    if program.benchmark and schedule.benchmark_positions:
        index = np.full(len(points), np.nan)
        index[schedule.benchmark_positions] = benchmark_closes(program.benchmark, schedule.benchmark_days, sync=sync)
    codes = [code for code, _ in members]
    raw, factors = _load_panel(program, members, days, points)
    observations: list[ChipObservation] = []
    inputs, notes = load_inputs(program, codes, points, days, raw, sync=sync, history=schedule.formula_history,
                                factors=factors, observations=observations)
    raw.update(inputs)
    paths = None
    if factors is not None:
        paths = {k: raw[k] for k in ("open", "high", "low", "close")}
        _signal_prices(program, raw, factors)
        notes.append("公式中的日线开高低收按当日原价，直接跨日运算包含除权缺口。复权涨幅请用 return_pct 指标。路径按事件日复权。")
    market, context = load_market(program.market, points, schedule.size, len(codes), sync=sync)
    raw.update(market)
    warnings = [f"{basis}。统计仅供研究，不构成投资建议。", *notes]
    if history:
        warnings.extend(history.warnings)
    if any(None in row.values.values() for row in context):
        warnings.append("部分市场环境值未知，请核对指数窗口或市场日线截面。")
    simulator = build_execution(program, codes, points, paths or raw, sync=sync) if program.execution else None
    if simulator:
        endpoint = "D+N+1 开盘" if simulator.options.exit_at == "next_open" else "D+N 收盘"
        warnings.append(f"模拟从 D+1 开盘至 {endpoint}，按给定费用独立计算，检查 T+1、停牌、限价与全日容量。价格路径仍止于 D+N 收盘。")
    if not members:
        warnings.append("所选范围没有成员，请核对股票池和行业。")
    if index is not None and not np.isfinite(index[schedule.benchmark_positions]).all():
        warnings.append("基准行情不完整，请启用同步并核对基准代码与数据权限。")
    if not history and program.exclude_st and any(not name.strip() or name == code for code, name in members):
        warnings.append("缺少当前上市简称的股票无法核对 ST 或退市标记，按未知处理。")
    if not history and (plan.uses_industry or program.needs_industry) and not all(industries):
        warnings.append("缺少行业归属的股票不参与行业对照。")
    if any(c.field.endswith("_days") and c.window is None for c in columns):
        warnings.append("仅能确定下界的连续段按未知处理。")
    def evaluate(compiled: Plan) -> tuple[ProgramPanel, np.ndarray]:
        values, matches, counts = evaluate_program(
            compiled, raw, history.industries if history else industries, index,
            active=history.active if history else None,
        )
        panel = ProgramPanel(
            program=program, members=members, industries=industries, excluded=excluded, points=points,
            eligible=schedule.eligible, values=values, booleans={k for k, v in compiled.rules.items() if v.boolean},
            counts=counts, index=index, history=history, simulator=simulator, path_prices=paths, factors=factors,
            market_context=context,
        )
        return panel, matches

    main, matches = evaluate(plan)
    if program.sweep:
        warnings.append("第一组参数对应主结果。比较多组会带来选择偏差，验证区间也不能反复用于调参。")
        first, baseline, sampled = main.trial(matches, None, schedule.trials[0][0], main=True, on_event=on_event)
        result = main.report(matches, warnings, on_event, sampled=sampled, capture=capture)
        trials = [first]
        for params, compiled in schedule.trials[1:]:
            panel, other_matches = evaluate(compiled)
            trials.append(panel.trial(other_matches, baseline, params)[0])
        result.sweep = sensitivity(program.sweep, trials)
    else:
        result = main.report(matches, warnings, on_event, capture=capture)
    result.chip_observations = observations
    result.market = context[-program.lookback_days:]
    return result
