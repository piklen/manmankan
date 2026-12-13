"""历史成交模拟的同日证据。按有效事件日只读取可能出现的进出日。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from kan.core.event_samples import sample_mask
from kan.data import market_events, ohlc_history
from kan.data.tushare import _normalize_symbol_to_ts
from kan.domain.programs import ResearchProgram, SourcePlan
from kan.infra.log import redact_text

_RAW = ("open", "close", "vol", "adj_factor")


@dataclass
class ExecutionFacts:
    opening: np.ndarray
    closing: np.ndarray
    volume: np.ndarray
    factor: np.ndarray
    upper: np.ndarray
    lower: np.ndarray
    suspended: np.ndarray


def _sessions(program: ResearchProgram, points: list[date]) -> list[int]:
    if program.execution is None or program.paths is None:
        return []
    positions: set[int] = set()
    for j in np.flatnonzero(sample_mask(program, points)).tolist():
        for window in program.paths.windows:
            end = j + program.execution.exit_offset(window)
            if end > j + 1 and end < len(points):
                positions.update((j + 1, end))
    return sorted(positions)


def execution_plan(program: ResearchProgram, points: list[date]) -> list[SourcePlan]:
    dates = [points[k] for k in _sessions(program, points)]
    if not dates:
        return []
    plans = []
    for api in ("stk_limit", "suspend_d"):
        missing = [
            day for day in dates if market_events._read_or_sync(
                api, day.strftime("%Y%m%d"), False, require_down=api == "stk_limit",
            ) is None
        ]
        plans.append(SourcePlan(
            source="stk_limit/up_down" if api == "stk_limit" else api,
            first_date=dates[0], last_date=dates[-1], sessions=len(dates), missing_dates=missing,
        ))
    return plans


def load_execution_facts(
    program: ResearchProgram, codes: list[str], points: list[date], *, sync: bool,
) -> ExecutionFacts:
    # 复用主程序同步后的原价截面。不能从按截止日归一的复权价格推导涨跌停或最低佣金。
    shape = (len(codes), len(points))
    facts = ExecutionFacts(*(np.full(shape, np.nan) for _ in range(7)))
    if not codes:
        return facts
    tickers = pd.Index([_normalize_symbol_to_ts(code) for code in codes])
    for k in _sessions(program, points):
        td = points[k].strftime("%Y%m%d")
        path = ohlc_history._facts_path(td)
        if path.is_file():
            raw = pd.read_parquet(path)
            market_events._check_day(raw, td)
            if raw.ts_code.duplicated().any() or not set(_RAW) <= set(raw):
                raise ValueError(f"{td} 原始日线重复或缺少成交模拟所需的价格、成交量、因子")
            aligned = raw.set_index("ts_code").reindex(tickers)
            for key, array in zip(_RAW, (facts.opening, facts.closing, facts.volume, facts.factor), strict=True):
                array[:, k] = pd.to_numeric(aligned[key], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        try:
            limits = market_events._read_or_sync("stk_limit", td, sync, require_down=True)
            halts = market_events._read_or_sync("suspend_d", td, sync)
        except (ValueError, TypeError, OSError) as exc:
            raise ValueError(f"{td} 成交约束资料不可用，{redact_text(str(exc))}") from exc
        if limits is not None:
            aligned = limits.set_index("ts_code").reindex(tickers)
            facts.upper[:, k] = aligned.up_limit.to_numpy(dtype=float, na_value=np.nan)
            facts.lower[:, k] = aligned.down_limit.to_numpy(dtype=float, na_value=np.nan)
        if halts is not None:
            facts.suspended[:, k] = tickers.isin(halts.loc[halts.suspend_type == "S", "ts_code"])
    return facts
