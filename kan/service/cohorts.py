"""复用逐股日线与复权口径，一次读取多批名单所需的交易日。"""

from __future__ import annotations

from datetime import date
from typing import Any

from kan.core.cohorts import member_outcome, summarize_cohorts
from kan.core.event_paths import PathOptions
from kan.domain.cohorts import (
    CohortBatchResult,
    CohortMember,
    CohortRequest,
    CohortResult,
    CohortStats,
    CohortSummary,
)
from kan.service import market_study as study


def run_cohorts(request: CohortRequest, *, sync: bool = False) -> CohortResult:
    from kan.data.ohlc_history import fetch_missing_facts

    sessions, cutoff = study.resolve_market_calendar(request.as_of, cache_only=not sync)
    positions = {day: i for i, day in enumerate(sessions) if day <= cutoff}
    batches = sorted(request.batches, key=lambda b: b.date)
    dates_by_code: dict[str, list[date]] = {}
    # 每个事件保留完整交易日序列。相距很远的两批之间不必额外读取无关行情。
    needed = {cutoff}
    for batch in batches:
        if batch.date not in positions:
            raise ValueError(f"事件日 {batch.date} 必须是不晚于观察截止日的市场交易日")
        start = positions[batch.date]
        end = min(start + max(request.windows), positions[cutoff])
        needed.update(sessions[start:end + 1])
        for code in batch.pool:
            dates_by_code.setdefault(code, []).append(batch.date)

    days = sorted(needed)
    if sync:
        fetch_missing_facts(days)
    read = study.cached_history_reader(list(dates_by_code), days)
    options = PathOptions(windows=request.windows)
    outcomes: dict[date, dict[str, CohortMember]] = {batch.date: {} for batch in batches}
    for code, events in dates_by_code.items():
        try:
            frame = read(code)
        except study.CachedHistoryUnavailableError:
            frame = None
        for day in events:
            outcomes[day][code] = member_outcome(frame, day, options)
    return summarize_cohorts([
        CohortBatchResult(
            date=batch.date, pool=batch.pool, groups=batch.groups,
            outcomes={code: outcomes[batch.date][code] for code in batch.pool},
        )
        for batch in batches
    ], request.windows, cutoff)


def cohort_output(
    result: CohortResult, *, summary: bool = False, counts_only: bool = False,
) -> dict[str, Any]:
    """精简输出不含代码及原始研究文字。仅计数时再省去逐日表。"""
    if counts_only:
        return result.model_dump(mode="json", include=set(CohortStats.model_fields))
    if summary:
        return result.model_dump(mode="json", include=set(CohortSummary.model_fields))
    return result.model_dump(mode="json")
