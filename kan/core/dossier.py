"""仅保留截止日前可核对的披露，按报告期而非资料到达顺序拆分单季。"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from kan.domain.dossier import (
    DOSSIER_FIELDS,
    DossierDisclosure,
    DossierPeriod,
    DossierRequest,
    DossierSource,
    DossierSubject,
    DossierUserEvent,
)

_QUARTERS = ((3, 31), (6, 30), (9, 30), (12, 31))


def _prior(period: date, count: int) -> date:
    """按自然季倒推，不跨过缺报季。"""
    year, quarter = divmod(period.year * 4 + period.month // 3 - 1 - count, 4)
    return date(year, *_QUARTERS[quarter])


@dataclass(frozen=True)
class Filing:
    source: str
    period: date
    disclosed: date
    values: dict[str, float | None]


@dataclass(frozen=True)
class _Version:
    disclosed: date
    values: dict[str, float]
    conflicts: list[str]


def _merge(rows: list[Filing]) -> _Version:
    """同日版本号不提供修订的可见时刻。只有各行一致的字段能保留。"""
    values = {}
    conflicts = []
    for field in rows[0].values:
        options = {row.values[field] for row in rows}
        if len(options) > 1:
            conflicts.append(field)
        elif (value := options.pop()) is not None and math.isfinite(value):
            values[field] = value
    return _Version(rows[0].disclosed, values, conflicts)


def _visible(
    filings: Iterable[Filing], as_of: date,
) -> tuple[dict[date, dict[str, _Version]], list[DossierDisclosure]]:
    within: dict[tuple[date, date, str], list[Filing]] = defaultdict(list)
    for row in filings:
        period = row.period
        if (period.month, period.day) not in _QUARTERS or period.year < 1900:
            continue
        if period <= row.disclosed < as_of:
            within[period, row.disclosed, row.source].append(row)

    latest: dict[date, dict[str, _Version]] = defaultdict(dict)
    timeline: dict[tuple[date, date], DossierDisclosure] = {}
    for (period, disclosed, source), rows in sorted(within.items()):
        if (period, disclosed) not in timeline:
            timeline[period, disclosed] = DossierDisclosure(
                date=period, disclosed_on=disclosed, sources=[], redisclosed=[], conflicts=[],
            )
        event = timeline[period, disclosed]
        event.sources.append(source)
        if source in latest[period]:
            event.redisclosed.append(source)
        version = _merge(rows)
        event.conflicts.extend(version.conflicts)
        latest[period][source] = version
    return latest, list(timeline.values())


def _delta(values: dict[str, float], base: dict[str, float]) -> dict[str, float]:
    # 金额以元返回，先按来源的十进制数值相减，避免累计额拆成单季时出现分以下的浮点尾差。
    return {k: float(Decimal(str(v)) - Decimal(str(base[k]))) for k, v in values.items()
            if k in base and math.isfinite(v - base[k])}


def _periods(
    request: DossierRequest, latest: dict[date, dict[str, _Version]],
) -> list[DossierPeriod]:
    if not latest:
        return []
    amounts = {}
    quarters = {}
    for period, reports in latest.items():
        amounts[period] = {k: v for report in reports.values() for k, v in report.values.items()}
    for period, values in amounts.items():
        # 现金期初和期末虽列于现金流量表，也不能按年内累计金额相减。
        flows = {k: v for k, v in values.items() if DOSSIER_FIELDS[k].basis == "year_to_date"}
        quarters[period] = flows if period.month == 3 else _delta(flows, amounts.get(_prior(period, 1), {}))

    def comparable(when: date) -> dict[str, float]:
        balances = {k: v for k, v in amounts.get(when, {}).items() if DOSSIER_FIELDS[k].basis == "period_end"}
        return {**balances, **quarters.get(when, {})}

    end = max(latest)
    result = []
    for step in range(1 if request.view == "latest" else request.quarters):
        period = _prior(end, step)
        reports = latest.get(period, {})
        values = amounts.get(period, {})
        single = quarters.get(period, {})
        last_year = _prior(period, 4)
        result.append(DossierPeriod(
            period=period, disclosed_on={k: v.disclosed for k, v in reports.items()},
            values=values, missing=[k for k in request.fields if k not in values],
            conflicts=[k for report in reports.values() for k in report.conflicts],
            yoy_delta=_delta(values, amounts.get(last_year, {})), quarter=single,
            quarter_delta=_delta(comparable(period), comparable(_prior(period, 1))),
            quarter_yoy_delta=_delta(single, quarters.get(last_year, {})),
        ))
    return result


def build_subject(
    request: DossierRequest, code: str, filings: Iterable[Filing], sources: dict[str, DossierSource],
) -> DossierSubject:
    """仅从已过滤的版本计算覆盖与时间轴长度，避免通过计数泄露未来披露。"""
    latest, disclosures = _visible(filings, request.as_of)
    statuses = sources.copy()
    for key in sources:
        visible = {p: versions[key].disclosed for p, versions in latest.items() if key in versions}
        if visible:
            statuses[key] = DossierSource(
                status="available", periods=len(visible),
                latest_period=max(visible), latest_disclosure=max(visible.values()),
            )
    subject = DossierSubject(symbol=code, sources=statuses)
    if request.view != "timeline":
        subject.periods = _periods(request, latest)
    if request.view != "latest":
        events: list[DossierDisclosure | DossierUserEvent] = [*disclosures]
        events.extend(
            DossierUserEvent(**event.model_dump()) for event in request.events if event.symbol == code
            and event.date < request.as_of and event.disclosed_on < request.as_of
        )
        events.sort(key=lambda item: (item.disclosed_on, item.date), reverse=True)
        subject.timeline_total = len(events)
        subject.timeline = events[:request.timeline_limit]
    return subject
