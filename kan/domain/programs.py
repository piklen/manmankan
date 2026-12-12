"""研究定义和结果契约。输入校验在读取数据之前完成。"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from kan.core.event_paths import EventPath, PathOptions, PathSummary
from kan.core.formulas import BARS, Plan, compile_program
from kan.domain.execution import ExecutionOptions, ExecutionPath, ExecutionSummary
from kan.domain.historical_scope import HistoricalScopeOptions
from kan.domain.market_study import MemberSelection, StudyColumn, StudyModel, TrendScope
from kan.domain.research_inputs import ResearchInput
from kan.domain.trials import Sweep, SweepResult

BenchmarkCode = Annotated[str, Field(
    pattern=r"^(?:[0-9]{6}\.(?:SH|SZ|BJ)|ETF:[0-9]{6}\.(?:SH|SZ))$",
    description="指数如 000300.SH，场内基金使用 ETF:510300.SH。两者不可混作同一序列。",
)]


class MarketInput(StudyModel):
    field: Literal["advance_pct", "decline_pct", "median_pct", "amount_yi", "valid_count",
                   "return_pct", "ma_gap_pct", "drawdown_pct", "volatility_pct"]
    benchmark: BenchmarkCode | None = Field(default=None, description="指数或 ETF 代码，独立于后续路径基准")
    window: int = Field(default=1, ge=1, le=360, strict=True)

    @model_validator(mode="after")
    def validate_source(self) -> MarketInput:
        indexed = self.field in {"return_pct", "ma_gap_pct", "drawdown_pct", "volatility_pct"}
        if indexed != bool(self.benchmark):
            raise ValueError("指数与 ETF 指标需选 benchmark，全市场涨跌分布和成交额不接受 benchmark")
        if not indexed and self.window != 1:
            raise ValueError("市场分布取当日值，移动窗口请在公式中使用 mean 等函数")
        if self.field == "volatility_pct" and self.window < 2:
            raise ValueError("波动率至少需要两个日变化")
        return self


class MarketPoint(StudyModel):
    date: dt.date
    values: dict[str, float | None]
    valid_stocks: int | None


class ProgramBuckets(StudyModel):
    metric: str = Field(min_length=1, max_length=64)
    cuts: list[Annotated[float, Field(strict=True)]] = Field(
        min_length=1, max_length=20, description="按升序切分，等于边界时归入右组，缺值单列",
    )

    @model_validator(mode="after")
    def increasing(self) -> ProgramBuckets:
        if any(a >= b for a, b in zip(self.cuts, self.cuts[1:], strict=False)):
            raise ValueError("分组边界必须严格递增")
        return self


class ProgramAnalysis(StudyModel):
    timeline: bool = Field(default=False, strict=True, description="逐日核对主条件、前一交易日的名单变化和实际入样数")
    compare: list[str] = Field(default_factory=list, max_length=12, description="对照的布尔步骤，各自独立取样")
    breakdown: Literal["industry", "month", "date"] | ProgramBuckets | None = Field(
        default=None, description="主事件入样后按事件日分组，不改变采样规则",
    )
    common_windows: bool = Field(default=False, strict=True, description="另统计所有观察窗口都完整的主事件")
    explain: list[str] = Field(default_factory=list, max_length=50, description="逐只核查截止日的指标、步骤和匹配状态")
    sample_dates: list[dt.date] = Field(default_factory=list, max_length=252, description="仅在这些交易日采样，不截断指标与路径")

    @model_validator(mode="after")
    def normalize(self) -> ProgramAnalysis:
        from kan.storage.watchlist_models import _normalize_symbol

        self.explain = list(dict.fromkeys(_normalize_symbol(code) for code in self.explain))
        self.compare = list(dict.fromkeys(self.compare))
        self.sample_dates = sorted(set(self.sample_dates))
        return self


class FrozenScope(StudyModel):
    """固定经过范围过滤后的全部成员，保留同行对照需要的未命中股票。"""

    captured_at: AwareDatetime
    selection: MemberSelection
    members: dict[str, tuple[Annotated[str, Field(max_length=200)], Annotated[str, Field(max_length=120)] | None]] = Field(
        min_length=1, max_length=10_000, description="六位代码映射到 [简称, 行业或 null]",
    )
    excluded_st: int = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def consistent_members(self) -> FrozenScope:
        query = self.selection
        requested = set(query.codes)
        if self.excluded_st and not query.exclude_st:
            raise ValueError("未排除 ST 时排除数量必须为零")
        for code, (name, industry) in self.members.items():
            if not (code.isascii() and code.isdigit() and len(code) == 6):
                raise ValueError("固定范围的成员代码必须为六位数字")
            if (
                (requested and code not in requested) or not query.includes_board(code) or query.excludes_name(name)
                or (query.industries and (industry or "未分类") not in query.industries)
            ):
                raise ValueError("固定成员与原股票范围不符，请重新固定范围")
        return self


class ProgramTemplate(TrendScope):
    """模板载入计算步骤，事件由使用者明确填写。"""

    title: str = Field(default="日线研究程序", min_length=1, max_length=120)
    lookback_days: int = Field(default=60, ge=1, le=252, description="含截止日的市场交易日数")
    sample_policy: Literal["first", "every", "non_overlapping"] = "first"
    metrics: dict[str, StudyColumn] = Field(default_factory=dict, max_length=32)
    inputs: dict[str, ResearchInput] = Field(default_factory=dict, max_length=24, description="公告财务、估值、资金、已结束周月和分钟区间")
    market: dict[str, MarketInput] = Field(default_factory=dict, max_length=12, description="全市场情绪与指定指数或 ETF 环境变量")
    historical_scope: HistoricalScopeOptions | None = None
    sweep: Sweep | None = None
    execution: ExecutionOptions | None = None
    rules: dict[str, str] = Field(default_factory=dict, max_length=32)
    event: str = Field(max_length=1024)
    benchmark: BenchmarkCode | None = None
    paths: PathOptions | None = None
    analysis: ProgramAnalysis | None = None
    detail_offset: int = Field(default=0, ge=0, le=2_520_000, strict=True, description="按日期倒序、代码升序跳过的事件条数")
    detail_limit: int = Field(default=200, ge=1, le=5000, description="最多返回多少条事件明细，汇总使用所有样本")
    frozen_scope: FrozenScope | None = Field(default=None, description="固定本机成员、名称和行业。仅使用固定范围操作生成。")


class ResearchProgram(ProgramTemplate):
    event: str = Field(min_length=1, max_length=1024)

    @property
    def needs_previous_day(self) -> bool:
        return self.sample_policy == "first" or bool(self.analysis and self.analysis.timeline)

    @property
    def daily_factors(self) -> bool:
        return bool(self.historical_scope or self.sweep or self.inputs or self.execution or self.market)

    def member_selection(self) -> MemberSelection:
        return MemberSelection.model_validate({k: getattr(self, k) for k in MemberSelection.model_fields})

    def compiled_trials(self) -> list[tuple[dict[str, int | float], Plan]]:
        axes = self.sweep.combinations() if self.sweep else [{}]
        variables = [*self.metrics, *self.inputs, *self.market]
        return [(args, compile_program(variables, self.rules, self.event, self.benchmark, args)) for args in axes]

    @model_validator(mode="after")
    def validate_program(self) -> ResearchProgram:
        if self.historical_scope and (self.frozen_scope or self.universe == "personal"):
            raise ValueError("历史范围不与固定范围或当前个人池混用，请选全市场或明确代码池")
        if self.execution and not self.paths:
            raise ValueError("成交模拟需要指定 paths.windows")
        if self.sweep:
            if not self.paths:
                raise ValueError("参数实验需要指定 paths.windows")
            if self.as_of and self.sweep.validation_start and self.sweep.validation_start > self.as_of:
                raise ValueError("验证起点不能晚于截止日")
        if self.frozen_scope:
            if self.as_of is None:
                raise ValueError("固定范围需要明确截止日")
            if self.member_selection() != self.frozen_scope.selection:
                raise ValueError("股票范围已固定，请先解除固定再更改范围条件")
        if self.compare_to is not None:
            raise ValueError("研究程序用 lag 比较历史值，不接受 compare_to")
        if any(column.field == "shape_distance" for column in self.metrics.values()):
            raise ValueError("形态距离需要指定参照，请在形态搜索中使用")
        if self.sample_policy == "non_overlapping" and self.paths is None:
            raise ValueError("不重叠取样需要指定 paths.windows")
        plan = self.compiled_trials()[0][1]
        if self.analysis:
            options = self.analysis
            if options.common_windows and not self.paths:
                raise ValueError("共同样本统计需要指定 paths.windows")
            for name in options.compare:
                if name not in plan.rules or not plan.rules[name].boolean:
                    raise ValueError(f"独立对照必须引用已定义的布尔步骤 · {name}")
            if isinstance(options.breakdown, ProgramBuckets):
                name = options.breakdown.metric
                if name not in BARS and name not in self.metrics and name not in self.inputs and name not in self.market and (
                    name not in plan.rules or plan.rules[name].boolean
                ):
                    raise ValueError(f"分组必须引用数值指标、日线字段或数值步骤 · {name}")
            if self.as_of and any(day > self.as_of for day in options.sample_dates):
                raise ValueError("指定入样日期不能晚于截止日")
        return self


class ProgramExample(StudyModel):
    id: str
    title: str
    description: str
    program: ProgramTemplate


class ProgramRequest(StudyModel):
    program: ResearchProgram
    sync: bool = False


class SourcePlan(StudyModel):
    source: str
    first_date: dt.date
    last_date: dt.date
    sessions: int
    missing_dates: list[dt.date]


class ProgramPlan(StudyModel):
    as_of: dt.date
    first_date: dt.date
    sample_days: int
    formula_history: int
    metric_bars: int
    combinations: int = 1
    sources: list[SourcePlan]
    notes: list[str]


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
    execution: list[ExecutionPath] = Field(default_factory=list)


class RuleReport(StudyModel):
    name: str
    coverage: ProgramCoverage
    overlap: int = Field(description="截止日同时满足主事件和本条件的证券数")
    matched_codes: list[str] = Field(default_factory=list)
    summaries: list[PathSummary]
    execution: list[ExecutionSummary] = Field(default_factory=list)


class GroupReport(StudyModel):
    name: str
    events: int
    summaries: list[PathSummary]
    execution: list[ExecutionSummary] = Field(default_factory=list)


class ProgramCheck(StudyModel):
    symbol: str
    name: str | None
    industry: str | None
    close: float | None
    in_scope: bool
    matched: bool | None
    peer_counts: dict[str, int] = Field(default_factory=dict)
    reason: str | None
    values: dict[str, float | bool | None]


class DayChanges(StudyModel):
    comparable: int = Field(description="两个交易日均在范围内且可判断的股票数")
    entered: int = Field(description="未命中转为命中")
    continued: int = Field(description="两日都命中")
    exited: int = Field(description="命中转为未命中")
    previous_unknown: int = Field(description="前日未知，当日命中")
    current_unknown: int = Field(description="前日命中，当日未知")
    joined: int = Field(description="前日在范围外，当日命中")
    left: int = Field(description="前日命中，当日在范围外")


class DayCodes(StudyModel):
    baseline: list[str] = Field(description="仅无前一交易日时列出当日全部命中")
    entered: list[str]
    continued: list[str]
    exited: list[str]
    previous_unknown: list[str]
    current_unknown: list[str]
    joined: list[str]
    left: list[str]


class ProgramDayStats(StudyModel):
    date: dt.date
    total: int
    evaluated: int
    missing: int
    matched: int
    matched_pct: float | None = Field(description="命中数占可判断数的百分比，无可判断成员时为空")
    eligible: bool = Field(description="是否允许在这一天采样")
    events: int = Field(description="按采样规则实际入样的主事件数")
    previous_date: dt.date | None
    changes: DayChanges | None


class ProgramDay(ProgramDayStats):
    codes: DayCodes

    def matched_codes(self) -> list[str]:
        rows = self.codes
        return sorted([*rows.baseline, *rows.entered, *rows.continued, *rows.previous_unknown, *rows.joined])


class _AnalysisStats(StudyModel):
    comparisons: list[RuleReport]
    groups: list[GroupReport]
    common_summaries: list[PathSummary]
    explanations: list[ProgramCheck]


class ResearchReport(_AnalysisStats):
    timeline: list[ProgramDay] = Field(default_factory=list, description="按市场交易日升序，包含不可入样日")
    timeline_names: dict[str, str] = Field(default_factory=dict, description="逐日名单检索用的目录简称，历史范围取截止日仍在范围内的简称")


class _AnalysisSummary(_AnalysisStats):
    timeline: list[ProgramDayStats] = Field(default_factory=list)


class ProgramStats(StudyModel):
    as_of: dt.date
    first_date: dt.date
    coverage: ProgramCoverage
    summaries: list[PathSummary]
    warnings: list[str]
    sweep: SweepResult | None = None
    execution: list[ExecutionSummary] = Field(default_factory=list)


class ProgramSummary(ProgramStats):
    analysis: _AnalysisSummary | None = None
    matched_codes: list[str]


class ProgramResult(ProgramStats):
    analysis: ResearchReport | None = None
    program: ResearchProgram
    scope_codes: list[str]
    market: list[MarketPoint] = Field(default_factory=list)
    scope_daily: dict[str, int] = Field(default_factory=dict, description="历史范围每日实际成员数")
    current: list[ProgramRow]
    events: list[ProgramRow]
    truncated: bool
