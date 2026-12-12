"""可编程日线研究。所有入口复用同一份定义、交易日历和样本规则。"""
from __future__ import annotations

import datetime as dt
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from kan.core.event_paths import EventPath, PathAccumulator, PathOptions, PathSummary, event_path
from kan.core.formulas import BARS, FUNCTIONS, Plan, compile_program, evaluate_program
from kan.domain.market_study import StudyColumn, StudyModel
from kan.service import market_study as study
from kan.service.trend_search import TrendScope, _trend_scope


class ProgramTemplate(TrendScope):
    """模板载入计算步骤，事件由使用者明确填写。"""

    title: str = Field(default="日线研究程序", min_length=1, max_length=120)
    lookback_days: int = Field(default=60, ge=1, le=252, description="含截止日的市场交易日数")
    sample_policy: Literal["first", "every", "non_overlapping"] = "first"
    metrics: dict[str, StudyColumn] = Field(default_factory=dict, max_length=32)
    rules: dict[str, str] = Field(default_factory=dict, max_length=32)
    event: str = Field(max_length=1024)
    benchmark: str | None = Field(default=None, pattern=r"^[0-9]{6}\.(SH|SZ|BJ)$")
    paths: PathOptions | None = None
    detail_limit: int = Field(default=200, ge=1, le=5000, description="最多返回多少条事件明细，汇总使用所有样本")


class ResearchProgram(ProgramTemplate):
    event: str = Field(min_length=1, max_length=1024)

    @model_validator(mode="after")
    def validate_program(self) -> ResearchProgram:
        if self.compare_to is not None:
            raise ValueError("研究程序用 lag 比较历史值，不接受 compare_to")
        if any(column.field == "shape_distance" for column in self.metrics.values()):
            raise ValueError("形态距离需要指定参照，请在形态搜索中使用")
        if self.sample_policy == "non_overlapping" and self.paths is None:
            raise ValueError("不重叠取样需要指定 paths.windows")
        compile_program(self.metrics, self.rules, self.event, self.benchmark)
        return self


class ProgramExample(StudyModel):
    id: str
    title: str
    description: str
    program: ProgramTemplate


class ProgramRequest(StudyModel):
    program: ResearchProgram
    sync: bool = False


class ProgramCoverage(StudyModel):
    total: int
    evaluated: int
    matched: int
    missing: int
    excluded_st: int
    historical_total: int
    historical_evaluated: int
    historical_matched: int
    events: int


class ProgramRow(StudyModel):
    date: dt.date
    symbol: str
    name: str
    industry: str | None
    close: float
    values: dict[str, float | bool | None]
    peer_counts: dict[str, int]
    paths: list[EventPath]


class ProgramStats(StudyModel):
    as_of: dt.date
    first_date: dt.date
    coverage: ProgramCoverage
    summaries: list[PathSummary]
    warnings: list[str]


class ProgramSummary(ProgramStats):
    matched_codes: list[str]


class ProgramResult(ProgramStats):
    program: ResearchProgram
    scope_codes: list[str]
    current: list[ProgramRow]
    events: list[ProgramRow]
    truncated: bool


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
            "窗口 n 为 1–360 日的整数常量，缺数据或除数为零记为未知。横截面至少需要两个有效成员。",
            "first 只采前日明确未满足、今日满足的事件。当前匹配独立于历史取样。",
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


def _select(matches: np.ndarray, start: int, program: ResearchProgram) -> np.ndarray:
    selected = matches == 1
    selected[:, :start] = False
    if program.sample_policy == "first":
        selected[:, 0] = False
        selected[:, 1:] &= matches[:, :-1] == 0
    if program.sample_policy == "non_overlapping":
        assert program.paths is not None
        span = max(program.paths.windows)
        for row in selected:
            end = -1
            for index in np.flatnonzero(row).tolist():
                if index <= end:
                    row[index] = False
                else:
                    end = index + span
    return selected


def _report(
    program: ResearchProgram, plan: Plan, members: list[tuple[str, str]], industries: list[str | None],
    excluded: int, points: list[dt.date], panel: dict[str, np.ndarray], index: np.ndarray | None,
) -> ProgramResult:
    env, matches, counts = evaluate_program(plan, panel, industries, index)
    start = max(0, len(points) - program.lookback_days)
    selected = _select(matches, start, program)
    history = matches[:, start:]
    coverage = ProgramCoverage(
        total=len(members), evaluated=int(np.isfinite(matches[:, -1]).sum()),
        matched=int((matches[:, -1] == 1).sum()), missing=int(np.isnan(matches[:, -1]).sum()),
        excluded_st=excluded, historical_total=history.size, historical_evaluated=int(np.isfinite(history).sum()),
        historical_matched=int((history == 1).sum()), events=int(selected.sum()),
    )
    booleans = {name for name, rule in plan.rules.items() if rule.boolean}

    def row(i: int, j: int, paths: list[EventPath]) -> ProgramRow:
        values: dict[str, float | bool | None] = {}
        for name in [*program.metrics, *program.rules]:
            x = env[name][i, j]
            values[name] = None if not np.isfinite(x) else (bool(x) if name in booleans else float(x))
        return ProgramRow(
            symbol=members[i][0], name=members[i][1], industry=industries[i], date=points[j],
            close=env["close"][i, j], values=values, paths=paths,
            peer_counts={name: int(sizes[i, j]) for name, sizes in counts.items()},
        )

    current = [row(int(i), -1, []) for i in np.flatnonzero(matches[:, -1] == 1)]
    # 按日期逆序、同日代码正序确定要显示的明细。历史汇总始终遍历完整样本。
    detail: set[tuple[int, int]] = set()
    for j in range(len(points) - 1, start - 1, -1):
        remaining = program.detail_limit - len(detail)
        if not remaining:
            break
        detail.update((int(i), j) for i in np.flatnonzero(selected[:, j])[:remaining])
    events = []
    stats = PathAccumulator(program.paths) if program.paths else None
    if stats and program.paths:
        for i in range(len(members)):
            if not selected[i].any():
                continue
            frame = pd.DataFrame({name: panel[name][i] for name in ("high", "low", "close")}, index=points)
            frame["valid"] = np.isfinite(panel["close"][i])
            flags = [None if np.isnan(x) else bool(x) for x in matches[i]]
            for j in np.flatnonzero(selected[i]).tolist():
                paths = event_path(frame, j, program.paths, flags)
                stats.add(paths)
                if (i, j) in detail:
                    events.append(row(i, j, paths))
    else:
        events = [row(i, j, []) for i, j in detail]
    events.sort(key=lambda item: (-item.date.toordinal(), item.symbol))
    warnings = [
        "按当前股票范围、名称及行业回看历史，存在存续偏差。统计仅供研究，不构成投资建议。",
    ]
    if not members:
        warnings.append("所选范围没有成员，请核对股票池和行业。")
    if coverage.historical_evaluated < coverage.historical_total:
        warnings.append("部分股票日条件未知，可能缺少行情、完整窗口或可用的对照数据。未知不计入未匹配。")
    if index is not None and not np.isfinite(index).all():
        warnings.append("基准指数行情不完整，请启用同步并核对指数代码与数据权限。")
    if program.exclude_st and any(not name.strip() or name == code for code, name in members):
        warnings.append("缺少当前上市简称的股票无法核对 ST 或退市标记，按未知处理。")
    if plan.uses_industry and not all(industries):
        warnings.append("缺少行业归属的股票不参与行业对照。")
    if any(c.field.endswith("_days") and c.window is None for c in program.metrics.values()):
        warnings.append("仅能确定下界的连续段按未知处理。")
    if coverage.events > len(events):
        warnings.append(f"仅列出最近 {len(events)} 条事件，统计覆盖全部 {coverage.events} 条。")
    return ProgramResult(
        program=program, as_of=points[-1], first_date=points[start], scope_codes=[code for code, _ in members],
        coverage=coverage, current=current, events=events, summaries=stats.summaries() if stats else [],
        truncated=coverage.events > len(events), warnings=warnings,
    )


def run_program(program: ResearchProgram, *, sync: bool = False) -> ProgramResult:
    """只在显式同步时获取数据。截断至 as_of 后分别计算逐日条件、历史取样和后续路径。"""
    from kan.data.index_history import index_closes
    from kan.data.ohlc_history import fetch_missing_facts

    plan = compile_program(program.metrics, program.rules, program.event, program.benchmark)
    calendar, cutoff = study.resolve_market_calendar(program.as_of, cache_only=not sync)
    sessions = [day for day in calendar if day <= cutoff]
    columns = list(program.metrics.values())
    bars = max((c.history_bars for c in columns), default=1)
    if any(c.field.endswith("_days") and c.window is None for c in columns):
        bars = max(bars, 180)
    points = sessions[-(program.lookback_days + plan.history + int(program.sample_policy == "first")):]
    days = sessions[-(len(points) + bars - 1):]
    if sync:
        fetch_missing_facts(days)
        study.sync_market_metrics([(c.field, c.window) for c in columns], days, points)
        if program.universe == "all" or program.exclude_st or program.industries or plan.uses_industry:
            study.refresh_market_directory()
    members, mapping, _, excluded = _trend_scope(program)
    members.sort()
    codes = [code for code, _ in members]
    industries = [mapping.get(code) for code in codes]
    index = index_closes(program.benchmark, points, sync=sync) if plan.uses_index and program.benchmark else None
    panel = _load_panel(program, members, days, points)
    return _report(program, plan, members, industries, excluded, points, panel, index)
