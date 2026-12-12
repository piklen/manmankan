"""研究定义和结果契约。输入校验在读取数据之前完成。"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from kan.core.event_paths import EventPath, PathOptions, PathSummary
from kan.core.formulas import BARS, compile_program
from kan.domain.market_study import MemberSelection, StudyColumn, StudyModel, TrendScope

BenchmarkCode = Annotated[str, Field(
    pattern=r"^(?:[0-9]{6}\.(?:SH|SZ|BJ)|ETF:[0-9]{6}\.(?:SH|SZ))$",
    description="指数如 000300.SH，场内基金使用 ETF:510300.SH。两者不可混作同一序列。",
)]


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

    def member_selection(self) -> MemberSelection:
        return MemberSelection.model_validate({k: getattr(self, k) for k in MemberSelection.model_fields})

    @model_validator(mode="after")
    def validate_program(self) -> ResearchProgram:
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
        plan = compile_program(self.metrics, self.rules, self.event, self.benchmark)
        if self.analysis:
            options = self.analysis
            if options.common_windows and not self.paths:
                raise ValueError("共同样本统计需要指定 paths.windows")
            for name in options.compare:
                if name not in plan.rules or not plan.rules[name].boolean:
                    raise ValueError(f"独立对照必须引用已定义的布尔步骤 · {name}")
            if isinstance(options.breakdown, ProgramBuckets):
                name = options.breakdown.metric
                if name not in BARS and name not in self.metrics and (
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


class RuleReport(StudyModel):
    name: str
    coverage: ProgramCoverage
    overlap: int = Field(description="截止日同时满足主事件和本条件的证券数")
    matched_codes: list[str] = Field(default_factory=list)
    summaries: list[PathSummary]


class GroupReport(StudyModel):
    name: str
    events: int
    summaries: list[PathSummary]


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


class ResearchReport(StudyModel):
    comparisons: list[RuleReport]
    groups: list[GroupReport]
    common_summaries: list[PathSummary]
    explanations: list[ProgramCheck]


class ProgramStats(StudyModel):
    as_of: dt.date
    first_date: dt.date
    analysis: ResearchReport | None = None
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
