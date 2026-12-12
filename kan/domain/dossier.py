"""按披露日期核对多季财务变化及自带事件。"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, StringConstraints, model_validator

from kan.domain.market_study import StudyModel
from kan.domain.research import STATEMENT_FIELDS

_Symbol = Annotated[str, Field(pattern=r"^[0-9]{6}$")]
_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
DossierView = Literal["full", "latest", "timeline"]
DEFAULT_FIELDS = ("revenue", "n_income_attr_p", "n_cashflow_act", "total_assets", "roe")


class DossierField(StudyModel):
    source: str
    label: str
    unit: Literal["元", "%"]
    basis: Literal["year_to_date", "period_end", "period_begin", "reported"]


def _field_catalog() -> dict[str, DossierField]:
    fields = {
        key: DossierField(source="fina_indicator", label=label, unit="%", basis="reported")
        for key, label in (("roe", "净资产收益率"), ("or_yoy", "营业收入同比"), ("netprofit_yoy", "净利润同比"))
    }
    for source, items in STATEMENT_FIELDS.items():
        for key, label in items:
            fields[key] = DossierField(
                source=source.value, label=label, unit="元",
                basis="period_end" if source == "balancesheet" or key == "c_cash_equ_end_period" else
                "period_begin" if key == "c_cash_equ_beg_period" else "year_to_date",
            )
    return fields


DOSSIER_FIELDS = _field_catalog()


class DossierEvent(StudyModel):
    symbol: _Symbol
    date: dt.date = Field(description="已发生的事件日期")
    disclosed_on: dt.date = Field(description="首次可核对这条事件的披露日期")
    kind: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    title: _Text
    source: _Text


class DossierRequest(StudyModel):
    codes: list[_Symbol] = Field(min_length=1, max_length=20)
    as_of: dt.date = Field(description="自然日，披露日期和事件发生日都必须早于此日")
    quarters: int = Field(default=4, ge=1, le=20, strict=True, description="按最新可见报告期往前连续列示的季数")
    fields: list[str] = Field(
        default_factory=lambda: list(DEFAULT_FIELDS), max_length=len(DOSSIER_FIELDS),
        description="仅查所选字段的来源。自带事件时可传空数组。可用字段 " + ", ".join(DOSSIER_FIELDS),
    )
    events: list[DossierEvent] = Field(default_factory=list, max_length=2_000, description="用户提供的事件，单独标记来源")
    timeline_limit: int = Field(default=20, ge=1, le=200, strict=True, description="每只股票最近的可见披露及事件条数")
    view: DossierView = "full"

    @model_validator(mode="after")
    def validate_request(self) -> DossierRequest:
        self.codes = list(dict.fromkeys(self.codes))
        self.fields = list(dict.fromkeys(self.fields))
        if self.as_of > dt.datetime.now(ZoneInfo("Asia/Shanghai")).date():
            raise ValueError("截止日不能晚于今天")
        if not self.fields and not self.events:
            raise ValueError("请指定财务字段或提供结构化事件")
        if self.view == "latest" and not self.fields:
            raise ValueError("latest 需要至少一个财务字段")
        if any(field not in DOSSIER_FIELDS for field in self.fields):
            raise ValueError("包含未知财务字段，请核对字段目录")
        if any(event.symbol not in self.codes for event in self.events):
            raise ValueError("事件代码必须在本次请求范围内")
        return self


class DossierSource(StudyModel):
    status: Literal["available", "no_visible_rows", "missing_cache", "invalid_cache", "sync_failed"]
    periods: int = 0
    latest_period: dt.date | None = None
    latest_disclosure: dt.date | None = None
    failure: str | None = None


class DossierPeriod(StudyModel):
    period: dt.date
    disclosed_on: dict[str, dt.date]
    values: dict[str, float]
    missing: list[str]
    conflicts: list[str]
    yoy_delta: dict[str, float] = Field(description="原报表值减上年同期，百分比指标为百分点差")
    quarter: dict[str, float] = Field(description="只拆解年初累计金额，年内缺紧邻前期时不计算")
    quarter_delta: dict[str, float] = Field(description="单季金额或期末余额减紧邻前季同口径数值")
    quarter_yoy_delta: dict[str, float] = Field(description="单季金额减上年同季金额")


class DossierDisclosure(StudyModel):
    origin: Literal["financial"] = "financial"
    date: dt.date = Field(description="报告期末")
    disclosed_on: dt.date
    sources: list[str]
    redisclosed: list[str] = Field(description="同报告期在更早日期已有可见披露的来源")
    conflicts: list[str]


class DossierUserEvent(DossierEvent):
    origin: Literal["user"] = "user"


class DossierSubject(StudyModel):
    symbol: str
    sources: dict[str, DossierSource]
    periods: list[DossierPeriod] | None = None
    timeline_total: int | None = None
    timeline: list[DossierDisclosure | DossierUserEvent] | None = None


class DossierReport(StudyModel):
    ok: bool
    command: Literal["dossier"] = "dossier"
    as_of: dt.date
    view: DossierView
    fields: dict[str, DossierField]
    subjects: list[DossierSubject]
    notes: list[str]
    disclaimer: str = "仅供研究。历史数据不预示未来，不构成投资建议。"
