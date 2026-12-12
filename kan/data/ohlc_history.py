"""固定截止日的日线证据：原始 OHLC × 当日因子 / 截止日因子。"""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from kan.data.tushare import TushareDataContractError, _post_tushare_api, _resolve_config
from kan.storage.paths import DATA_DIR, atomic_write_parquet

RAW_FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,pct_chg,vol,amount"
FACTOR_FIELDS = "ts_code,trade_date,adj_factor"
PRICE_BASIS = "raw_adj_factor_v1"
MARKET_BATCH_SOURCE = "tushare_market_batch"


def _query(api: str, params: dict, fields: str) -> pd.DataFrame:
    token, endpoint = _resolve_config()
    if not token:
        raise RuntimeError("日线证据需要已配置的 TuShare 凭证")
    data, error = _post_tushare_api(
        endpoint=endpoint, token=token, api_name=api, params=params, fields=fields,
    )
    if data is None:
        detail = error.msg if error else "无数据"
        raise RuntimeError(f"{api}: {detail}")
    df = pd.DataFrame(data.get("items", []), columns=data.get("fields", []))
    missing = set(fields.split(",")) - set(df.columns)
    if missing or df.empty:
        raise TushareDataContractError(api, f"空响应或缺少字段 {sorted(missing)}")
    return df


def load_mainboard_universe() -> pd.DataFrame:
    """不使用自选、热榜或缺少市场分类的代码缓存。"""
    fields = "ts_code,symbol,name,industry,market,exchange,list_status,list_date"
    df = _query("stock_basic", {"list_status": "L"}, fields)
    if len(df) < 5000 or df["symbol"].duplicated().any():
        raise TushareDataContractError("stock_basic", "全市场代码表不完整或代码重复")
    pool = df[
        df["market"].eq("主板") & df["list_status"].eq("L")
        & ((df["exchange"].eq("SSE") & df["symbol"].str.startswith("60"))
           | (df["exchange"].eq("SZSE") & df["symbol"].str.startswith("00")))
    ].copy()
    if set(pool["exchange"]) != {"SSE", "SZSE"}:
        raise TushareDataContractError("stock_basic", "主板股票池缺少沪市或深市")
    return pool.sort_values("symbol").reset_index(drop=True)


def load_session_dates(as_of: date, count: int) -> list[str]:
    """沪深官方交易日历必须一致；不使用工作日启发式补日期。"""
    start = as_of - timedelta(days=count * 2 + 60)
    params = {"start_date": start.strftime("%Y%m%d"), "end_date": as_of.strftime("%Y%m%d")}
    calendars = []
    for exchange in ("SSE", "SZSE"):
        df = _query("trade_cal", {**params, "exchange": exchange}, "exchange,cal_date,is_open")
        if not df["exchange"].eq(exchange).all() or df["cal_date"].duplicated().any():
            raise TushareDataContractError("trade_cal", "交易所不匹配或日期重复")
        expected = pd.date_range(start, as_of).strftime("%Y%m%d").tolist()
        if sorted(df["cal_date"].astype(str)) != expected:
            raise TushareDataContractError("trade_cal", "日历存在缺日或越界日期")
        calendars.append(sorted(df.loc[pd.to_numeric(df["is_open"]).eq(1), "cal_date"].astype(str)))
    if calendars[0] != calendars[1] or len(calendars[0]) < count:
        raise TushareDataContractError("trade_cal", "沪深日历不一致或交易日不足")
    if calendars[0][-1] != as_of.strftime("%Y%m%d"):
        raise ValueError("--as-of 必须是已完成收盘的交易日")
    return calendars[0][-count:]


def _daily_frame(api: str, td: str, fields: str) -> pd.DataFrame:
    frame = _query(api, {"trade_date": td}, fields)
    if (len(frame) < 3000 or not frame["trade_date"].astype(str).eq(td).all()
            or frame["ts_code"].duplicated().any()):
        raise TushareDataContractError(api, f"{td} 截面不完整、日期不符或代码重复")
    return frame


def _facts_path(td: str) -> Path:
    return DATA_DIR / f"ohlc_facts_v1_{td}.parquet"


def latest_cached_session(sessions: list[date]) -> date | None:
    """只提示请求范围内最近的本地截面，实际覆盖仍由用户选择后重新核验。"""
    return next(
        (day for day in reversed(sessions) if _facts_path(day.strftime("%Y%m%d")).is_file()),
        None,
    )


def fetch_missing_facts(
    sessions: list[date], *, on_progress: Callable[[int, int, str], None] | None = None,
) -> dict:
    """显式补缺；不改写已有原始截面，也不物化逐股派生文件。"""
    fetched = 0
    for index, session in enumerate(sessions, 1):
        td = session.strftime("%Y%m%d")
        if not _facts_path(td).exists():
            _daily_evidence(td, refresh=False)
            fetched += 1
        if on_progress is not None:
            on_progress(index, len(sessions), session.isoformat())
    return {"as_of": sessions[-1].isoformat(), "sessions": len(sessions),
            "fetched": fetched, "existing": len(sessions) - fetched}


def _daily_evidence(td: str, *, refresh: bool, require_factors: bool = False) -> pd.DataFrame:
    # 缓存原始价格和因子，不缓存随未来分红变化的 qfq 分母。
    path = _facts_path(td)
    if path.exists() and not refresh:
        daily = pd.read_parquet(path)
        if not require_factors or daily.attrs.get("factor_scope") == "trade_date":
            return daily
        # 旧截面只留有报价股票的因子；仅补本次截止日，不重新获取旧 OHLC。
        daily = daily.drop(columns="adj_factor", errors="ignore")
    else:
        daily = _daily_frame("daily", td, RAW_FIELDS)
    factors = _daily_frame("adj_factor", td, FACTOR_FIELDS)
    merged = daily.merge(factors, on=["ts_code", "trade_date"], how="outer", validate="one_to_one")
    # 声明保留了该日期的因子响应形状，不表示所有股票均有报价或因子。
    merged.attrs = {**daily.attrs, "factor_scope": "trade_date"}
    atomic_write_parquet(merged, path)
    return merged


def load_adjusted_history(
    dates: list[str], *, refresh: bool = False, max_workers: int = 8,
    on_progress: Callable[[int, int, str, int], None] | None = None,
) -> pd.DataFrame:
    """复用原始日线与因子缓存，整个窗口只使用截止日的一个分母。"""
    frames = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        loaded = executor.map(
            lambda td: _daily_evidence(td, refresh=refresh, require_factors=td == dates[-1]),
            dates,
        )
        for completed, frame in enumerate(loaded, 1):
            frames.append(frame)
            if on_progress is not None:
                quotes = int(frame[["open", "high", "low", "close"]].notna().all(axis=1).sum())
                on_progress(completed, len(dates), dates[completed - 1], quotes)
    return adjust_history(pd.concat(frames, ignore_index=True), dates[-1])


def _adjust_prices(prices, factors, base):
    # 先乘后舍入抵消原价与因子乘积的浮点尾差，逐股与按日路径共用。
    return (prices * factors).round(10) / base


def adjust_history(raw: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """保留 raw_* 和 adj_factor，让同一份输入可独立复核。"""
    df = raw.copy()
    if "amount" not in df:
        df["amount"] = np.nan
    df["symbol"] = df["ts_code"].str.split(".").str[0]
    df["date"] = df["trade_date"].astype(str)
    quote_rows = df[["open", "high", "low", "close", "vol", "amount"]].notna().any(axis=1)
    for col in ("open", "high", "low", "close", "vol", "amount", "adj_factor"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    base = df.loc[df["date"].eq(as_of)].set_index("symbol")["adj_factor"]
    df["base_factor"] = df["symbol"].map(base)
    valid_factors = (
        np.isfinite(df[["adj_factor", "base_factor"]]).all(axis=1)
        & df["adj_factor"].gt(0) & df["base_factor"].gt(0)
    )
    for col in ("open", "high", "low", "close"):
        df[f"raw_{col}"] = df[col]
        df[col] = _adjust_prices(df[col], df["adj_factor"], df["base_factor"]).where(valid_factors)
    # 仅排除原本无报价的因子行；报价存在但因子错误时保留原始证据供严格校验。
    df = df.loc[quote_rows]
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    df.attrs = {"price_basis": PRICE_BASIS, "price_basis_date": date.fromisoformat(as_of).isoformat()}
    return df


class CachedDailyHistory:
    """一次查询内按日只读一次；存数值矩阵，避免为每只股票重新读取全市场。"""

    def __init__(self, symbols: list[str], sessions: list[date], *, daily_factors: bool = False):
        self.cutoff = sessions[-1]
        self.indices = pd.Index(symbols)
        self.days = np.asarray(sessions, dtype=object)
        self.columns = ["open", "high", "low", "close", "volume", "amount"]
        self.values: np.ndarray | None = None
        self.has_quote: np.ndarray | None = None
        self.loaded = np.zeros(len(sessions), dtype=bool)
        self.factors: np.ndarray | None = None
        if not symbols or (not daily_factors and not _facts_path(self.cutoff.strftime("%Y%m%d")).is_file()):
            return
        paths = [_facts_path(day.strftime("%Y%m%d")) for day in sessions]
        self.loaded = np.array([path.is_file() for path in paths])
        self.days = self.days[self.loaded]
        paths = [path for path, present in zip(paths, self.loaded, strict=True) if present]
        self.values = np.full((len(symbols), len(paths), len(self.columns)), np.nan)
        self.has_quote = np.zeros((len(symbols), len(paths)), dtype=bool)
        base = np.full(len(symbols), np.nan)
        if daily_factors:
            # 时间外检验先用不依赖截止日的累计价格计算相对变化，再按每个信号日自身的因子换算。
            self.factors = np.full_like(self.has_quote, np.nan, dtype=float)
            base.fill(1.0)
        fields = ["ts_code", "trade_date", "open", "high", "low", "close", "vol", "amount", "adj_factor"]
        # 截止日先读，获得该日因子分母（可以只有因子、没有成交），以后每个日期只读一次。
        filters = None
        if len(symbols) == 1:
            # 下钻单股时，先在 Parquet 内筛选代码，避免向 pandas 解码几千只无关股票。
            filters = [("ts_code", "in", [f"{symbols[0]}.{exchange}" for exchange in ("SH", "SZ", "BJ")])]
        for idx in reversed(range(len(paths))):
            td = self.days[idx].strftime("%Y%m%d")
            try:
                # 旧截面可能没有 amount，不为探测可选列重复读取同一天。
                daily = pd.read_parquet(paths[idx], filters=filters)
                if "amount" not in daily:
                    daily["amount"] = np.nan
                if missing := set(fields).difference(daily.columns):
                    raise ValueError(f"缺少字段 {sorted(missing)}")
            except (OSError, ValueError, TypeError) as exc:
                raise ValueError(f"本地原始日线截面 {td} 无法读取或缺少必要字段，请核对并修复该日期的行情文件") from exc
            codes = daily["ts_code"].str.slice(0, 6)
            if codes.duplicated().any() or not daily.trade_date.astype(str).eq(td).all():
                raise ValueError(f"本地日线截面 {td} 日期不符或代码重复")
            indices = self.indices.get_indexer(codes)
            keep = indices >= 0
            target = indices[keep]
            quotes = daily.loc[keep, fields[2:]].apply(pd.to_numeric, errors="coerce").to_numpy(
                dtype=float, na_value=np.nan,
            )
            factor = quotes[:, -1]
            if self.factors is not None:
                self.factors[target, idx] = factor
            elif self.days[idx] == self.cutoff:
                base[target] = factor
            valid = np.isfinite(factor) & (factor > 0) & np.isfinite(base[target]) & (base[target] > 0)
            self.has_quote[target, idx] = ~np.isnan(quotes[:, :5]).all(axis=1)
            self.values[target[valid], idx, :4] = _adjust_prices(
                quotes[valid, :4], factor[valid, None], base[target[valid], None],
            )
            # 成交量和成交额均保留日线原始值（手、千元），不随复权因子调整。
            self.values[target, idx, 4:] = quotes[:, 4:6]

    def get(self, symbol: str) -> pd.DataFrame | None:
        if self.values is None or self.has_quote is None:
            return None
        index = self.indices.get_loc(symbol)
        rows = self.has_quote[index]
        if not rows.any():
            return None
        frame = pd.DataFrame(self.values[index, rows], columns=self.columns)
        frame["date"] = self.days[rows]
        frame["_source"] = MARKET_BATCH_SOURCE
        if self.factors is not None:
            frame["adj_factor"] = self.factors[index, rows]
        else:
            frame.attrs.update(price_basis=PRICE_BASIS, price_basis_date=self.cutoff.isoformat())
        return frame
