"""按代码、来源和频率存储不复权分钟柱。日线研究只使用声明区间内的完整柱。"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from kan.core.returns import change_pct
from kan.data.tushare import _normalize_symbol_to_ts, _post_tushare_api, _resolve_config
from kan.domain.research_inputs import MinuteInput, _bar_ends, minutes
from kan.storage.paths import DATA_DIR, atomic_write_parquet

_FIELDS = ["open", "high", "low", "close", "volume", "amount"]
_COLUMNS = ["date", "minute", *_FIELDS]


def _fetch_tushare(code: str, freq: int, start: date, end: date) -> pd.DataFrame:
    token, endpoint = _resolve_config()
    if not token:
        raise ValueError("stk_mins 需要单独的 TuShare 分钟权限或自带 rows")
    symbol = _normalize_symbol_to_ts(code)
    data, err = _post_tushare_api(
        endpoint=endpoint, token=token, api_name="stk_mins",
        params={"ts_code": symbol, "freq": f"{freq}min", "start_date": f"{start} 09:30:00", "end_date": f"{end} 15:01:00"},
        fields="ts_code,trade_time,open,high,low,close,vol,amount",
    )
    if data is None:
        raise ValueError(f"stk_mins 不可用（{err.code if err else '无响应'}），请检查分钟权限、频率或自带 rows")
    raw = pd.DataFrame(data["items"], columns=data["fields"]).rename(columns={"vol": "volume"})
    if raw.empty:
        return pd.DataFrame(columns=_COLUMNS)
    if not {"ts_code", "trade_time", *_FIELDS} <= set(raw) or not raw.ts_code.eq(symbol).all() or len(raw) >= 8000:
        raise ValueError("stk_mins 返回字段不全、股票不符或可能截断")
    raw["stamp"] = pd.to_datetime(raw.trade_time, format="%Y-%m-%d %H:%M:%S")
    return raw


def _fetch_baostock(code: str, freq: int, start: date, end: date) -> pd.DataFrame:
    import baostock as bs

    from kan.data.sources import _bs_lock, _ensure_bs_login, _market_prefix

    symbol = _market_prefix(code, sep=".")
    fields = ["time", "code", *_FIELDS]
    records = []
    with _bs_lock:
        try:
            _ensure_bs_login()
            result = bs.query_history_k_data_plus(
                symbol, ",".join(fields), start_date=start.isoformat(), end_date=end.isoformat(),
                frequency=str(freq), adjustflag="3",
            )
            while str(result.error_code) == "0" and result.next():
                records.append(result.get_row_data())
        except (OSError, RuntimeError) as exc:
            raise ValueError("BaoStock 分钟数据连接失败，请检查数据源") from exc
    if str(result.error_code) != "0":
        raise ValueError(f"BaoStock 分钟查询失败，错误码 {result.error_code}")
    if not records:
        return pd.DataFrame(columns=_COLUMNS)
    raw = pd.DataFrame(records, columns=fields)
    if not raw.code.eq(symbol).all():
        raise ValueError("BaoStock 返回的股票与请求不符")
    raw["stamp"] = pd.to_datetime(raw.time, format="%Y%m%d%H%M%S%f")
    return raw


def _fetch(code: str, source: str, freq: int, days: list[date]) -> pd.DataFrame:
    """按真实日期区间分段，每段至多取 30 个交易日，1 分钟也不触及 8,000 行上限。"""
    fetch = _fetch_tushare if source == "tushare" else _fetch_baostock
    frames = []
    for offset in range(0, len(days), 30):
        span = days[offset:offset + 30]
        raw = fetch(code, freq, span[0], span[-1])
        if raw.empty:
            continue
        raw["date"] = raw.stamp.dt.date
        raw["minute"] = raw.stamp.dt.hour * 60 + raw.stamp.dt.minute
        if not (
            raw.date.isin(span) & raw.minute.isin(_bar_ends(freq)) & raw.stamp.eq(raw.stamp.dt.floor("min"))
        ).all() or raw.duplicated(["date", "minute"]).any():
            raise ValueError("分钟行情日期、结束时刻或重复记录不符合请求")
        for field in _FIELDS:
            raw[field] = pd.to_numeric(raw[field], errors="coerce")
        prices = raw[["open", "high", "low", "close"]]
        if not (
            np.isfinite(prices).all(axis=1) & prices.gt(0).all(axis=1)
            & raw.high.ge(prices.max(axis=1)) & raw.low.le(prices.min(axis=1))
        ).all():
            raise ValueError("分钟行情含无效开高低收价格")
        for field in ("volume", "amount"):
            raw[field] = raw[field].where(raw[field].ge(0) & np.isfinite(raw[field]))
        frames.append(raw[_COLUMNS])
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=_COLUMNS)


def _minute_frame(
    code: str, source: str, freq: int, days: list[date], ends: set[int], required: set[str], sync: bool,
) -> pd.DataFrame:
    if _normalize_symbol_to_ts(code).endswith(".BJ") and source == "baostock":
        return pd.DataFrame(columns=_COLUMNS)
    path = DATA_DIR / f"minutes_{source}_{freq}_{code}.parquet"
    table = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=_COLUMNS)
    keys = ["date", "minute"]
    if not set(_COLUMNS) <= set(table) or table.duplicated(keys).any():
        raise ValueError("本机分钟缓存字段不全或有重复记录")
    if sync:
        complete = table[table.minute.isin(ends)].dropna(subset=sorted(required))
        existing = complete.groupby("date").minute.nunique()
        missing = [d for d in days if existing.get(d, 0) != len(ends)]
        if missing:
            span = days[days.index(missing[0]):days.index(missing[-1]) + 1]
            fetched = _fetch(code, source, freq, span)
            if not fetched.empty:
                new = fetched[fetched.date.isin(missing)]
                if not new.empty:
                    if table.empty:
                        table = new
                    else:
                        table = table.set_index(keys).combine_first(new.set_index(keys)).reset_index()
                    atomic_write_parquet(table, path)
    return table[table.date.isin(days)]


def _aggregate(frame: pd.DataFrame, item: MinuteInput, days: list[date]) -> np.ndarray:
    """时段按 (start, end]，午休不计，任一预期柱缺失则当日未知。"""
    ends = item.ends
    part = frame[frame.minute.isin(ends)].sort_values(["date", "minute"])
    if part.empty:
        return np.full(len(days), np.nan)
    if part.duplicated(["date", "minute"]).any():
        raise ValueError("分钟行情中有重复柱")
    bars = part.groupby("date")
    n = len(ends)
    field = item.field
    if field in ("volume", "amount"):
        value = bars[field].sum(min_count=n)
    elif field == "vwap":
        volume = bars.volume.sum(min_count=n)
        value = bars.amount.sum(min_count=n) / volume.where(volume > 0)
    elif field == "return_pct":
        value = change_pct(bars.close.last(), bars.open.first())
    elif field == "amplitude_pct":
        value = (bars.high.max() - bars.low.min()) * 100 / bars.open.first()
    else:
        value = bars[field].agg({"open": "first", "high": "max", "low": "min", "close": "last"}[field])
    return value.where(bars.size() == n).reindex(days).to_numpy(dtype=float)


def minute_values(
    inputs: dict[str, MinuteInput], codes: list[str], days: list[date], *, sync: bool,
) -> dict[str, np.ndarray]:
    """同源同频只读取一次；自带分钟柱与本机缓存分开，避免悄悄拼合不同来源。"""
    values = {key: np.full((len(codes), len(days)), np.nan) for key in inputs}
    groups: dict[tuple[str, int], dict[str, MinuteInput]] = {}
    for key, item in inputs.items():
        if item.rows is None:
            groups.setdefault((item.source, item.freq), {})[key] = item
            continue
        rows: dict[str, list[dict]] = {}
        for row in item.rows:
            rows.setdefault(row.symbol, []).append({"minute": minutes(row.time), **row.model_dump(include={"date", *_FIELDS})})
        for i, code in enumerate(codes):
            if code in rows:
                values[key][i] = _aggregate(pd.DataFrame(rows[code]), item, days)
    for (source, freq), aliases in groups.items():
        ends = {end for entry in aliases.values() for end in entry.ends}
        fields = {entry.field for entry in aliases.values()}
        required = {"open", "high", "low", "close"}
        if fields & {"volume", "vwap"}:
            required.add("volume")
        if fields & {"amount", "vwap"}:
            required.add("amount")
        for i, code in enumerate(codes):
            raw = _minute_frame(code, source, freq, days, ends, required, sync)
            if raw.empty:
                continue
            for key, item in aliases.items():
                values[key][i] = _aggregate(raw, item, days)
    return values
