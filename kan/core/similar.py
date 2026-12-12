"""先按过去的特征确定邻近样本，再独立核对它们的后续价格。"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from kan.core.returns import change_pct
from kan.domain.similar import (
    MatchEvidence,
    MatchOutcome,
    SimilarCase,
    SimilarOptions,
    SimilarReport,
    SimilarWindow,
)

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel


def _features(
    panel: ProgramPanel, opts: SimilarOptions, rows: np.ndarray, ends: np.ndarray,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray]:
    """一行对应一个案例。只使用该日及以前的交易日，不补齐中断的数据。"""
    close = (panel.path_prices or panel.values)["close"]
    positions = ends[:, None] + np.arange(-opts.window, 1)
    prices = close[rows[:, None], positions]
    valid = np.isfinite(panel.values["close"][rows[:, None], positions]) & (prices > 0)
    daily = change_pct(prices[:, 1:], prices[:, :-1])
    daily[~valid.all(axis=1)] = np.nan
    volume = None
    if opts.volume_scale is not None:
        bars = panel.values["volume"][rows[:, None], positions[:, 1:]]
        base = bars.mean(axis=1)
        base[(base <= 0) | (bars < 0).any(axis=1)] = np.nan
        volume = change_pct(bars, base[:, None])
    fields = np.empty((len(rows), len(opts.fields)))
    for col, key in enumerate(opts.fields):
        fields[:, col] = panel.values[key][rows, ends]
    return daily, volume, fields


def _match(panel: ProgramPanel, opts: SimilarOptions, i: int, j: int) -> MatchEvidence:
    code, name = panel.members[i]
    return MatchEvidence(
        symbol=code, name=panel.history.names[i, j] if panel.history else name,
        industry=panel._industry(i, j), date=panel.points[j], start_date=panel.points[j - opts.window],
        fields={k: float(panel.values[k][i, j]) for k in opts.fields},
    )


def similar_cases(
    panel: ProgramPanel, matches: np.ndarray, selected: np.ndarray, opts: SimilarOptions,
) -> SimilarReport:
    last = len(panel.points) - 1
    ref = next((i for i, item in enumerate(panel.members) if item[0] == opts.reference), None)
    if ref is None or (panel.active is not None and not panel.active[ref, last]):
        raise ValueError("相似案例的参照股票不在截止日范围内")
    if last < opts.window:
        raise ValueError("参照股票的日历不足以覆盖相似窗口")
    industry = panel._industry(ref, last)
    if opts.same_industry and not industry:
        raise ValueError("参照股的行业未知，无法限定同行")
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        x, v, f = _features(panel, opts, np.array([ref]), np.array([last]))
    if not all(np.isfinite(item).all() for item in (x, v, f) if item is not None):
        raise ValueError("参照股缺少完整价格、成交量或所选数值变量，请检查窗口和数据")
    reference = _match(panel, opts, ref, last)
    horizons = []
    if opts.mode == "history":
        if panel.program.paths:
            horizons = panel.program.paths.windows
        rows, ends = np.nonzero(selected)
    else:
        rows = np.flatnonzero(matches[:, last] == 1)
        rows = rows[rows != ref]
        ends = np.full_like(rows, last)
    candidates = len(rows)
    # 即使候选属于另一只股票，也排除与参照特征区间共享交易日的行情。
    blocked = ends + max(horizons, default=0) >= last - opts.window if opts.mode == "history" else np.zeros(len(rows), bool)
    rows, ends = rows[~blocked], ends[~blocked]
    missing_industry = excluded_industry = 0
    if opts.same_industry:
        ids = (panel.history.industries[rows, ends] if panel.history
               else np.asarray(panel.industries, dtype=object)[rows])
        same = ids == industry
        missing_industry = int((~ids.astype(bool)).sum())
        excluded_industry = len(rows) - int(same.sum()) - missing_industry
        rows, ends = rows[same], ends[same]
    enough = ends >= opts.window
    missing = int((~enough).sum())
    rows, ends = rows[enough], ends[enough]
    distances = np.empty(len(rows))
    price_error = np.empty(len(rows))
    volume_error = np.empty(len(rows)) if v is not None else None
    components = 1 + int(v is not None) + len(opts.fields)
    scales = np.asarray(list(opts.fields.values()))
    # 仅保留每个候选的距离向量，避免为全市场 × 全年同时展开长窗口。
    for start in range(0, len(rows), 4096):
        part = slice(start, start + 4096)
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            prices, volume, values = _features(panel, opts, rows[part], ends[part])
            price_error[part] = np.sqrt(np.mean(np.square(prices - x), axis=1))
            squared = np.square(price_error[part] / opts.price_scale)
            if v is not None and volume is not None and volume_error is not None:
                assert opts.volume_scale is not None
                volume_error[part] = np.sqrt(np.mean(np.square(volume - v), axis=1))
                squared += np.square(volume_error[part] / opts.volume_scale)
            squared += np.square((values - f) / scales).sum(axis=1)
            distances[part] = np.sqrt(squared / components)
    valid = np.isfinite(distances)
    missing += int((~valid).sum())
    comparable = int(valid.sum())
    if opts.max_distance is not None:
        valid &= distances <= opts.max_distance
    eligible = np.flatnonzero(valid)
    order = np.lexsort((rows[eligible], -ends[eligible], distances[eligible]))
    ordered = eligible[order]
    _, first = np.unique(rows[ordered], return_index=True)
    if opts.one_per_symbol:
        ordered = ordered[np.sort(first)]
    cases = []
    for k in ordered[:opts.limit]:
        i, j = int(rows[k]), int(ends[k])
        evidence = _match(panel, opts, i, j)
        outcomes = []
        for horizon in horizons:
            path = panel.forward(horizon)
            col = j - path.start
            value = float(path.returns[i, col]) if path.complete[i, col] else None
            outcomes.append(MatchOutcome(
                window=horizon, return_pct=value, status="complete" if value is not None else "missing",
            ))
        cases.append(SimilarCase(
            **evidence.model_dump(), distance=float(distances[k]), price_rmse_pp=float(price_error[k]),
            volume_rmse_pp=float(volume_error[k]) if volume_error is not None else None,
            field_deltas={name: val - reference.fields[name] for name, val in evidence.fields.items()},
            outcomes=outcomes,
        ))
    summaries = []
    for col, horizon in enumerate(horizons):
        values = np.asarray([c.outcomes[col].return_pct for c in cases if c.outcomes[col].return_pct is not None])
        summaries.append(SimilarWindow(
            window=horizon, complete=len(values), missing=len(cases) - len(values),
            positive=int((values > 0).sum()), negative=int((values < 0).sum()), flat=int((values == 0).sum()),
            mean_return_pct=float(values.mean()) if values.size else None,
            median_return_pct=float(np.median(values)) if values.size else None,
        ))
    return SimilarReport(
        mode=opts.mode, reference=reference, candidates=candidates, excluded_time=int(blocked.sum()),
        missing_industry=missing_industry, excluded_industry=excluded_industry, missing_values=missing,
        comparable=comparable, within_distance=len(eligible), distinct_symbols=len(first),
        returned=len(cases), truncated=len(ordered) > len(cases), cases=cases, windows=summaries,
        notes=[
            "按距离从小到大，同距先取较近交易日再按代码排序。距离仅描述相似程度，不预测后续表现。",
            "历史候选取主事件已入样股票日。特征和后续区间均在参照窗口之前。仅汇总返回案例，缺口单列。"
            if opts.mode == "history" else "同日从截止日全部命中中排除参照股，未使用历史采样和后续窗口。",
        ],
    )
