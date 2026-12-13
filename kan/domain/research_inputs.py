"""研究公式的附加数值输入。每个别名对应一个可与日线对齐的序列。"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from kan.domain.market_study import StudyModel

_Symbol = Annotated[str, Field(pattern=r"^[0-9]{6}$")]
_Time = Annotated[str, Field(pattern=r"^(?:09|1[0-5]):[0-5][0-9]$")]
_Price = Annotated[float, Field(gt=0, strict=True)]
_Size = Annotated[float, Field(ge=0, strict=True)]


class ChipInput(StudyModel):
    kind: Literal["chip"]
    field: Literal["cost_5pct", "cost_15pct", "cost_50pct", "cost_85pct", "cost_95pct", "weight_avg", "winner_rate"]
    change: bool = Field(default=False, description="相邻观测日的成本复权变化率（%）或获利筹码占比变化（百分点）")
    verify_distribution: bool = Field(default=False, description="指定代码池逐股核对 cyq_chips 权重，明细缺失或异常时保留未知")


class ChipObservation(StudyModel):
    source: Literal["cyq_perf"] = "cyq_perf"
    date: dt.date
    available_date: dt.date
    status: str
    rows: int
    snapshot_sha256: str | None = None
    previous_sha256: str | None = None
    revised_rows: int = Field(default=0, description="与前一份本机同日截面相比，原有字段发生修订的证券数")
    valid: dict[str, int] = Field(default_factory=dict)
    detail_issues: dict[str, str] = Field(default_factory=dict)


class SeriesRow(StudyModel):
    symbol: _Symbol
    date: dt.date = Field(description="该数值的原始观测日")
    available_date: dt.date = Field(description="截至该交易日收盘已可见。仅在这一天匹配，盘后才收到的记录请填下一可用交易日")
    value: Annotated[float, Field(strict=True)] | None = Field(description="有限数值或 null，缺失不补零")

    @model_validator(mode="after")
    def check_date(self) -> SeriesRow:
        if self.available_date < self.date:
            raise ValueError("可见日不能早于原始观测日")
        return self


class SeriesInput(StudyModel):
    kind: Literal["series"]
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = Field(
        description="序列来源或版本说明，用于复核，不据此下载数据",
    )
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)] | None = Field(
        default=None, description="原值单位，仅记录，不做换算",
    )
    rows: list[SeriesRow] = Field(
        min_length=1, max_length=100_000, description="按股票代码和可见日精确匹配，每个股票日最多一条。不向前或向后填充。",
    )

    @model_validator(mode="after")
    def unique_rows(self) -> SeriesInput:
        if len({(row.symbol, row.available_date) for row in self.rows}) != len(self.rows):
            raise ValueError("自带序列中同一股票的可见日不能重复")
        return self


class FinanceRow(StudyModel):
    symbol: _Symbol
    end_date: dt.date
    ann_date: dt.date
    value: Annotated[float, Field(strict=True)] | None

    @model_validator(mode="after")
    def ordered(self) -> FinanceRow:
        if self.ann_date < self.end_date:
            raise ValueError("公告日不能早于报告期末")
        return self


class FinanceInput(StudyModel):
    kind: Literal["finance"]
    field: Literal["roe", "netprofit_yoy", "or_yoy"]
    rows: list[FinanceRow] | None = Field(
        default=None, min_length=1, max_length=100_000,
        description="可选自带披露记录，单位 %，从公告日之后的交易日可见。提供后不读取本机或网络财报。",
    )


class ValuationInput(StudyModel):
    kind: Literal["valuation"]
    field: Literal["pe_ttm", "pb", "ps_ttm", "dv_ttm", "total_mv", "circ_mv", "volume_ratio"]


class MoneyflowInput(StudyModel):
    kind: Literal["moneyflow"]
    field: Literal["net_amount", "buy_elg_amount", "buy_lg_amount", "buy_md_amount", "buy_sm_amount"]


class PeriodInput(StudyModel):
    kind: Literal["period"]
    period: Literal["week", "month"]
    field: Literal["open", "high", "low", "close", "volume", "return_pct", "ma_close"]
    window: int = Field(default=1, strict=True, ge=1, le=52, description="只用当日所在自然周或月之前已结束的周期")

    @model_validator(mode="after")
    def check_window(self) -> PeriodInput:
        if self.period == "month" and self.window > 36:
            raise ValueError("月线窗口最多为 36 个月")
        return self


def minutes(value: str) -> int:
    return int(value[:2]) * 60 + int(value[3:])


def _bar_ends(freq: int) -> list[int]:
    return [t for start in (570, 780) for t in range(start + freq, start + 121, freq)]


class MinuteRow(StudyModel):
    symbol: _Symbol
    date: dt.date
    time: _Time = Field(description="北京时间的柱结束时刻，HH:MM")
    open: _Price
    high: _Price
    low: _Price
    close: _Price
    volume: _Size | None = None
    amount: _Size | None = None

    @model_validator(mode="after")
    def prices(self) -> MinuteRow:
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("分钟柱高低价与开收盘价不一致")
        return self


class MinuteInput(StudyModel):
    kind: Literal["minute"]
    field: Literal["open", "high", "low", "close", "volume", "amount", "return_pct", "amplitude_pct", "vwap"]
    start: _Time
    end: _Time
    freq: Literal[1, 5, 15, 30, 60] = 5
    provider: Literal["baostock", "tushare"] | None = Field(
        default=None, description="1 分钟默认 TuShare，其余默认 BaoStock，不自动切换来源。"
    )
    rows: list[MinuteRow] | None = Field(
        default=None, min_length=1, max_length=100_000, description="自带原始分钟柱，量为股、额为元，提供后不再取其他来源。"
    )

    @property
    def source(self) -> str:
        return self.provider or ("tushare" if self.freq == 1 else "baostock")

    @property
    def ends(self) -> list[int]:
        return [t for t in _bar_ends(self.freq) if minutes(self.start) < t <= minutes(self.end)]

    @model_validator(mode="after")
    def aligned(self) -> MinuteInput:
        if self.provider and self.rows is not None:
            raise ValueError("分钟输入请在自带 rows 和 provider 中选择一种")
        if self.source == "baostock" and self.freq == 1:
            raise ValueError("BaoStock 不提供 1 分钟行情，可用 tushare 或自带 rows")
        ends = set(_bar_ends(self.freq))
        if not self.ends or minutes(self.start) + self.freq not in ends or minutes(self.end) not in ends:
            raise ValueError("分钟区间按交易时段 09:30–11:30、13:00–15:00 对齐，开始时刻须早于结束时刻")
        keys = set()
        for row in self.rows or []:
            key = (row.symbol, row.date, row.time)
            if minutes(row.time) not in ends or key in keys:
                raise ValueError("分钟柱结束时刻不符合频率或有重复记录")
            keys.add(key)
        return self


ResearchInput = Annotated[
    FinanceInput | ValuationInput | MoneyflowInput | PeriodInput | MinuteInput | SeriesInput | ChipInput,
    Field(discriminator="kind"),
]
