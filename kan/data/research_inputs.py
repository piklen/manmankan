"""把财报、日截面、完整周期、分钟区间与自带序列对齐到研究日。未知值永不从临近日回填。"""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from kan.core.returns import change_pct
from kan.data import fundamentals, metrics, moneyflow
from kan.data.minute_history import minute_values
from kan.data.tushare import _normalize_symbol_to_ts, _post_tushare_api, _resolve_config
from kan.domain.research_inputs import (
    ChipInput,
    ChipObservation,
    FinanceInput,
    MinuteInput,
    MoneyflowInput,
    PeriodInput,
    SeriesInput,
    ValuationInput,
)
from kan.storage.paths import atomic_write_parquet

if TYPE_CHECKING:
    from kan.domain.programs import ResearchProgram, SourcePlan


def input_history(program: ResearchProgram) -> int:
    """额外预留完整周、月与跨周期起点。仅用周期内最后一日的收盘计算均价。"""
    chip = max((1 + int(v.change) for v in program.inputs.values() if isinstance(v, ChipInput)), default=0)
    return max(chip, max((
        (5 if item.period == "week" else 23) * (item.window + 1)
        for item in program.inputs.values() if isinstance(item, PeriodInput)
    ), default=0))


def _period(item: PeriodInput, points: list[date], panel: dict[str, np.ndarray]) -> np.ndarray:
    """跨入新周期之后才读取前一周期。第一段可能从中间开始，不能当作完整周或月。"""
    close = panel["close"]
    result = np.full(close.shape, np.nan)
    keys = [d.isocalendar()[:2] if item.period == "week" else (d.year, d.month) for d in points]
    starts = [i for i, key in enumerate(keys) if i == 0 or key != keys[i - 1]] + [len(keys)]
    n = item.window
    for k in range(n, len(starts) - 1):
        first, target, stop = starts[k - n], starts[k], starts[k + 1]
        field = item.field
        if first == 0 and field not in {"close", "ma_close"}:
            continue
        valid = np.isfinite(close[:, first:target]).all(axis=1)
        if field == "return_pct":
            base = close[:, first - 1]
            with np.errstate(divide="ignore", invalid="ignore"):
                values = change_pct(close[:, target - 1], base)
        elif field == "ma_close":
            ends = np.array(starts[k - n + 1:k + 1]) - 1
            values = close[:, ends].mean(axis=1)
        elif field == "open":
            values = panel["open"][:, first]
        elif field == "close":
            values = close[:, target - 1]
        elif field == "high":
            values = panel["high"][:, first:target].max(axis=1)
        elif field == "low":
            values = panel["low"][:, first:target].min(axis=1)
        else:
            values = panel["volume"][:, first:target].sum(axis=1)
        result[:, target:stop] = np.where(valid & np.isfinite(values), values, np.nan)[:, None]
    return result


def _financial_series(frame: pd.DataFrame, field: str, days: list[date]) -> np.ndarray:
    """先以公告日切断未来，再取当时最新报告期。旧季报修订不能覆盖已知的新季报。"""
    values = np.full(len(days), np.nan)
    if not {"end_date", "ann_date", field} <= set(frame):
        return values
    raw = frame[["end_date", "ann_date", field]].copy()
    for name in ("end_date", "ann_date"):
        raw[name] = pd.to_datetime(raw[name], errors="coerce").dt.date
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    known = raw.dropna(subset=["end_date", "ann_date"]).drop_duplicates()
    if known.empty or not days:
        return values
    known = known[(known.ann_date >= known.end_date) & (known.ann_date < days[-1])]
    # 同披露日同报告期若有冲突，来源无法辨认当时可见版本，保留缺失。
    conflicts = known.duplicated(["end_date", "ann_date"], keep=False)
    rows = known.assign(**{field: known[field].mask(conflicts)}).drop_duplicates()
    reports = iter(rows.sort_values(["ann_date", "end_date"]).itertuples(index=False, name=None))
    entry = next(reports, None)
    latest, value = date.min, np.nan
    for j, day in enumerate(days):
        while entry and entry[1] < day:
            if entry[0] >= latest:
                latest, value = entry[0], entry[2]
            entry = next(reports, None)
        values[j] = value
    return values


def _financial(
    inputs: dict[str, FinanceInput], codes: list[str], days: list[date], sync: bool,
) -> dict[str, np.ndarray]:
    values = {key: np.full((len(codes), len(days)), np.nan) for key in inputs}
    local = {name: item for name, item in inputs.items() if item.rows is None}
    if local:
        ready = set(fundamentals.fetch_fundamentals(codes)) if sync else set(codes)
        if codes and not ready:
            raise ValueError("未取到任何财务公告，请检查 fina_indicator 权限、范围或自带 rows")
        for i, code in enumerate(codes):
            if code not in ready:
                continue  # 本次刷新失败时不能将残留旧文件当成已同步的历史公告。
            path = fundamentals._cache_path(code)
            if not path.exists():
                continue
            frame = pd.read_parquet(path)
            for key, item in local.items():
                values[key][i] = _financial_series(frame, item.field, days)
    for name, item in inputs.items():
        if item.rows is not None:
            rows: dict[str, list[dict]] = {}
            for row in item.rows:
                rows.setdefault(row.symbol, []).append(row.model_dump())
            for i, code in enumerate(codes):
                if code in rows:
                    values[name][i] = _financial_series(pd.DataFrame(rows[code]), "value", days)
    return values


def _flow(day: date, fields: set[str], sync: bool) -> pd.DataFrame | None:
    """不使用资金查询页的最近可用日回退。联网结果先核对交易日再写入缓存。"""
    td = day.strftime("%Y%m%d")
    path = moneyflow._cache_path(td)
    cached = pd.read_parquet(path) if path.exists() else None
    if (cached is not None and {"symbol", "trade_date"} <= set(cached) and not cached.empty
            and cached.trade_date.astype(str).isin([td, day.isoformat()]).all()
            and not cached.symbol.duplicated().any()
            and (not sync or all(f in cached and cached[f].notna().any() for f in fields))):
        return cached
    if not sync:
        return None
    token, endpoint = _resolve_config()
    if not token:
        raise ValueError("moneyflow 需要已配置的 TuShare 凭证")
    data, err = _post_tushare_api(
        endpoint=endpoint, token=token, api_name="moneyflow",
        params={"trade_date": td}, fields=moneyflow._TUSHARE_MONEYFLOW_FIELDS,
    )
    if data is None:
        raise ValueError(f"moneyflow 在 {day} 不可用（{err.code if err else '无响应'}），请检查数据源和权限")
    raw = moneyflow._to_tushare_moneyflow_df(data)
    if (raw is None or raw.empty or not {"symbol", "trade_date"} <= set(raw)
            or not raw.trade_date.astype(str).isin([td, day.isoformat()]).all()
            or raw.symbol.duplicated().any() or not raw.symbol.astype(str).str.fullmatch(r"[0-9]{6}").all()):
        raise ValueError(f"moneyflow 在 {day} 缺失或返回的日期、股票代码不符")
    normalized = moneyflow._normalize_moneyflow(raw)
    if not all(normalized[f].notna().any() for f in fields):
        raise ValueError(f"moneyflow 在 {day} 缺少所需的有效数据列")
    atomic_write_parquet(normalized, path)
    return normalized


def _point_days(
    program: ResearchProgram, points: list[date], history: int | None,
) -> list[date]:
    if history is None:
        return points
    required = program.lookback_days + history + int(program.needs_previous_day)
    return points[-required:]


def _by_code(
    program: ResearchProgram, codes: list[str], days: list[date], *, sync: bool,
) -> dict[str, np.ndarray]:
    finance = {k: v for k, v in program.inputs.items() if isinstance(v, FinanceInput)}
    minute = {k: v for k, v in program.inputs.items() if isinstance(v, MinuteInput)}
    values = _financial(finance, codes, days, sync)
    values.update(minute_values(minute, codes, days, sync=sync))
    supplied = {k: v for k, v in program.inputs.items() if isinstance(v, SeriesInput)}
    if supplied:
        symbols = {code: i for i, code in enumerate(codes)}
        positions = {day: j for j, day in enumerate(days)}
        for key, item in supplied.items():
            # 只对齐明确声明的可见日，不能把迟到的数值回写到观测日。
            data = np.full((len(codes), len(days)), np.nan)
            for row in item.rows:
                i, j = symbols.get(row.symbol), positions.get(row.available_date)
                if i is not None and j is not None and row.value is not None:
                    data[i, j] = row.value
            values[key] = data
    return values


def _date_fields(program: ResearchProgram, kind: str) -> dict[str, str]:
    return {
        k: v.field for k, v in program.inputs.items()
        if isinstance(v, (ValuationInput, MoneyflowInput)) and v.kind == kind
    }


def _by_date(
    program: ResearchProgram, codes: list[str], days: list[date], *, sync: bool,
) -> dict[str, np.ndarray]:
    values: dict[str, np.ndarray] = {}
    for kind in ("valuation", "moneyflow"):
        fields = _date_fields(program, kind)
        if not fields:
            continue
        for name in fields:
            values[name] = np.full((len(codes), len(days)), np.nan)
        for j, day in enumerate(days):
            table = metrics.exact_market_metrics(day, set(fields.values()), sync=sync) if kind == "valuation" else _flow(day, set(fields.values()), sync)
            if table is None:
                continue
            frame = table.set_index("symbol").reindex(codes)
            for key, field in fields.items():
                if field in frame:
                    values[key][:, j] = pd.to_numeric(frame[field], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    return values


def _chip_series(
    program: ResearchProgram, codes: list[str], points: list[date], dates: list[date],
    *, sync: bool, factors: np.ndarray | None, evidence: list[ChipObservation],
) -> dict[str, np.ndarray]:
    """盘后观测只对齐下一交易日。成本先乘观测日因子，再换至可见日基准。"""
    from kan.data.chip import chip_snapshot, distribution_issue

    inputs = {k: v for k, v in program.inputs.items() if isinstance(v, ChipInput)}
    if not inputs:
        return {}
    values = {k: np.full((len(codes), len(dates)), np.nan) for k in inputs}
    first = len(points) - len(dates)
    previous: dict[str, np.ndarray] = {}
    for j in range(max(1, first - int(any(v.change for v in inputs.values()))), len(points)):
        observed = points[j - 1]
        td = observed.strftime("%Y%m%d")
        frame, state = chip_snapshot(td, sync=sync)
        attrs = frame.attrs if frame is not None else {}
        record = ChipObservation(
            date=observed, available_date=points[j], status=state, rows=len(frame) if frame is not None else 0,
            snapshot_sha256=attrs.get("snapshot_sha256"), previous_sha256=attrs.get("previous_sha256"),
            revised_rows=attrs.get("revised_rows", 0),
        )
        evidence.append(record)
        indexed = frame.set_index("symbol").reindex(codes) if frame is not None else pd.DataFrame(index=codes)
        if frame is not None and any(v.verify_distribution for v in inputs.values()):
            for code in codes:
                issue = distribution_issue(code, td, sync=sync)
                if issue:
                    record.detail_issues[code] = issue
        for name, item in inputs.items():
            x = np.full(len(codes), np.nan)
            if item.field in indexed:
                x = pd.to_numeric(indexed[item.field], errors="coerce").to_numpy(dtype=float, na_value=np.nan, copy=True)
            price = item.field != "winner_rate"
            x[~np.isfinite(x) | (x < 0) | ((x > 100) & (not price))] = np.nan
            if item.verify_distribution and record.detail_issues:
                x[indexed.index.isin(record.detail_issues)] = np.nan
            if price and factors is not None:
                x *= factors[:, j - 1]
            if item.change:
                prior = previous.get(name, np.full(len(codes), np.nan))
                with np.errstate(divide="ignore", invalid="ignore"):
                    value = change_pct(x, prior) if price else x - prior
                previous[name] = x
            elif price and factors is not None:
                value = np.round(x / factors[:, j], 10)
            else:
                value = x
            record.valid[name] = int(np.isfinite(value).sum())
            if j >= first:
                values[name][:, j - first] = value
    return values


def load_inputs(
    program: ResearchProgram, codes: list[str], points: list[date], days: list[date],
    panel: dict[str, np.ndarray], *, sync: bool, history: int | None = None,
    factors: np.ndarray | None = None, observations: list[ChipObservation] | None = None,
) -> tuple[dict[str, np.ndarray], list[str]]:
    """只在公式和采样依赖的日期读取附加数据，长周期预热只依赖日线。"""
    if not program.inputs:
        return {}, []
    dates = _point_days(program, points, history)
    extra = _by_code(program, codes, dates, sync=sync)
    extra.update(_by_date(program, codes, dates, sync=sync))
    evidence = observations if observations is not None else []
    extra.update(_chip_series(program, codes, points, dates, sync=sync, factors=factors, evidence=evidence))
    notes = []
    if evidence:
        notes.append("cyq_perf 盘后估计仅下一交易日可见。成本为可见日基准元，变化为复权百分比。获利筹码为百分比、变化为百分点，不代表获利账户比例。")
        if any(row.revised_rows for row in evidence):
            notes.append("部分观测日的筹码估计有修订，使用本机当前版本。原截面按哈希留存，无法确认修订当时已可见。")
        states = sorted({row.status for row in evidence if row.status != "complete"})
        if states or any(row.detail_issues for row in evidence):
            notes.append(f"筹码截面或明细需核对（{', '.join(states) or 'cyq_chips'}），见 chip_observations。未返回的记录保留未知。")
    values: dict[str, np.ndarray] = {}
    for key, item in program.inputs.items():
        if isinstance(item, PeriodInput):
            series = _period(item, points, panel)
        else:
            series = np.full(panel["close"].shape, np.nan)
            series[:, -len(dates):] = extra[key]
        tradable = np.isfinite(panel["close"])
        series[~tradable | ~np.isfinite(series)] = np.nan
        values[key] = series
        count = int((tradable[:, -len(dates):] & np.isnan(series[:, -len(dates):])).sum())
        if count:
            notes.append(f"输入 {key} 有 {count} 个有日线的股票日缺少有效值（含公式预热日），已保留未知。")
    if any(isinstance(item, SeriesInput) for item in program.inputs.values()):
        notes.append("自带序列按股票代码和可见日精确匹配，不回填、顺延或换算单位。可见日和来源由输入方声明。")
    if any(isinstance(item, FinanceInput) for item in program.inputs.values()):
        notes.append("财务输入使用公告日之后可见的最新报告期。未取得公告的成员保留未知，请核对范围和权限。供应商若覆盖历史修订，不能恢复已丢失的旧版本。")
    if any(isinstance(item, MinuteInput) for item in program.inputs.values()):
        notes.append("分钟输入采用原始分钟柱，窗口完整才计入。与当日日线组合的条件在收盘后判断。")
        if any(isinstance(v, MinuteInput) and v.rows is None and v.source == "baostock" for v in program.inputs.values()) and any(
            _normalize_symbol_to_ts(code).endswith(".BJ") for code in codes
        ):
            notes.append("BaoStock 分钟输入仅支持沪深股票，北交所股票保留未知，可提供自带 rows。")
    return values, notes


def input_plan(
    program: ResearchProgram, points: list[date], days: list[date], *, history: int | None = None,
    codes: list[str] | None = None,
) -> tuple[list[SourcePlan], list[str]]:
    """按可见日期检查附加源。逐股输入的缺失日期表示当天至少一个成员没有完整值。"""
    from kan.domain.programs import SourcePlan

    if not program.inputs:
        return [], []
    sources: list[SourcePlan] = []
    notes: list[str] = []
    dates = _point_days(program, points, history)
    if any(isinstance(v, PeriodInput) for v in program.inputs.values()):
        notes.append("周月输入使用日线合成，只采用此前已结束的自然周期。")
    if codes is None and program.frozen_scope:
        codes = list(program.frozen_scope.members)
    if (codes is None and program.universe == "codes" and not program.historical_scope
            and not (program.industries or program.boards or program.exclude_st)):
        codes = program.codes
    needs_members = any(isinstance(v, (FinanceInput, MinuteInput, SeriesInput, ChipInput)) for v in program.inputs.values())
    if codes is None and needs_members:
        if program.historical_scope:
            notes.append("历史成员尚未解析，逐股输入资料需在运行时核查。")
        else:
            from kan.service.trend_search import _trend_scope

            codes = [code for code, _ in _trend_scope(program)[0]]
    if any(isinstance(v, ChipInput) for v in program.inputs.values()):
        evidence: list[ChipObservation] = []
        series = _chip_series(program, codes or [], points, dates, sync=False, factors=None, evidence=evidence)
        if evidence:
            missing = [row.date for row in evidence if not row.rows]
            missing.extend(row.date for row in evidence if row.available_date >= dates[0] and
                           any(row.valid[k] < len(codes or []) for k in series))
            sources.append(SourcePlan(
                source="cyq_perf", first_date=evidence[0].date, last_date=evidence[-1].date,
                sessions=len(evidence), missing_dates=sorted(set(missing)),
            ))
            if any(isinstance(v, ChipInput) and v.verify_distribution for v in program.inputs.values()):
                sources.append(SourcePlan(
                    source="cyq_chips", first_date=evidence[0].date, last_date=evidence[-1].date,
                    sessions=len(evidence), missing_dates=[row.date for row in evidence if not row.rows or row.detail_issues],
                ))
            notes.append("筹码列出观测日，下一交易日才可见。预检只核对输入行，成本换算还需两天因子。")
            if any(r.status == "unknown" for r in evidence):
                notes.append("部分筹码截面缺少分页完整性证据，不能据此证明覆盖全市场。")
    if codes is not None:
        for name, values in _by_code(program, codes, dates, sync=False).items():
            item = program.inputs[name]
            if isinstance(item, SeriesInput):
                source = "series"
            elif isinstance(item, (MinuteInput, FinanceInput)):
                source = "fina_indicator" if isinstance(item, FinanceInput) else f"{item.source}/{item.freq}min"
                if item.rows is not None:
                    source = "自带记录"
            else:
                continue
            sources.append(SourcePlan(
                source=f"{source}/{name}", first_date=dates[0], last_date=dates[-1], sessions=len(dates),
                missing_dates=[day for j, day in enumerate(dates) if not np.isfinite(values[:, j]).all()],
            ))
        if needs_members:
            notes.append(f"逐股输入核对 {len(codes)} 个成员。任一成员缺值都列出日期，停牌、上市前和未披露也可能导致缺值。")
    for kind, source in (("valuation", "daily_basic/valuation"), ("moneyflow", "moneyflow")):
        fields = set(_date_fields(program, kind).values())
        if fields:
            missing = []
            for day in dates:
                if kind == "valuation":
                    ready = metrics.cached_market_metrics(day, fields)[1]
                else:
                    flow = _flow(day, fields, False)
                    ready = flow is not None and all(f in flow and flow[f].notna().any() for f in fields)
                if not ready:
                    missing.append(day)
            sources.append(SourcePlan(
                source=source, first_date=dates[0], last_date=dates[-1], sessions=len(dates), missing_dates=missing,
            ))
    return sources, notes
