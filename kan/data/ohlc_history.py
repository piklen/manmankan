"""固定截止日的日线证据：原始 OHLC × 当日因子 / 截止日因子。"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from kan.data.tushare import TushareDataContractError, _post_tushare_api, _resolve_config
from kan.storage.paths import DATA_DIR, atomic_write_json, atomic_write_parquet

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
    if data.get("has_more") or (api in {"daily", "adj_factor"} and len(df) >= 6000):
        raise TushareDataContractError(api, "截面可能截断，未更新")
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


def _review_index() -> Path:
    return DATA_DIR / "ohlc_reviewed" / "index.json"


def _facts_path(td: str) -> Path:
    # 只在整批原子发布后才读取替代截面。旧日文件与此前复查的原件均保留。
    index = _review_index()
    if index.is_file():
        digest = json.loads(index.read_text(encoding="utf-8")).get(td)
        if digest:
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError(f"{td} 复查记录损坏")
            return index.parent / f"{td}_{digest}.parquet"
    return DATA_DIR / f"ohlc_facts_v1_{td}.parquet"


def reviewed_after(path: Path) -> bool:
    """较早物化的派生价格不能作为已核对结果继续使用。"""
    index = _review_index()
    return index.exists() and index.stat().st_mtime_ns > path.stat().st_mtime_ns


class Continuity:
    """倒序核对相邻报价。仅因子行不推进报价日，整张截面缺失则不能推断停牌。"""

    def __init__(self) -> None:
        self.later = pd.DataFrame()
        self.minor = 0
        self.breaks: dict[tuple[str, str], list[str]] = {}

    def observe(self, td: str, frame: pd.DataFrame) -> None:
        if frame.empty:
            return
        quotes = frame.set_index("ts_code")
        if not quotes.index.is_unique or not quotes.trade_date.astype(str).eq(td).all():
            raise ValueError(f"日线截面 {td} 日期不符或代码重复")
        close = pd.to_numeric(quotes.close, errors="coerce")
        valid = np.isfinite(close) & (close > 0)
        close = close[valid]
        factor = pd.to_numeric(quotes.adj_factor[valid], errors="coerce")
        if not self.later.empty:
            nxt = self.later.reindex(close.index)
            # 昨收按分、两端因子按四位小数传播舍入误差。直接比较复权金额，不限制真实涨跌。
            tolerance = .0051 * nxt.factor + .000051 * (close + nxt.reference)
            gap = (close * factor - nxt.reference * nxt.factor).abs()
            unknown = ~np.isfinite(nxt.reference) & (factor != nxt.factor) & nxt.factor.notna()
            # 比例误差在千分之一内另标小偏差，保留原始因子和真实涨跌，不改写历史门槛。
            residual = (gap > tolerance) & (factor > 0) & (nxt.factor > 0)
            minor = residual & (gap <= .001 * nxt.reference * nxt.factor)
            self.minor += int(minor.sum())
            invalid = (residual & ~minor) | (unknown & (factor > 0) & (nxt.factor > 0))
            for code in close.index[invalid]:
                self.breaks.setdefault((td, nxt.at[code, "day"]), []).append(code)
        reference = pd.Series(np.nan, index=close.index)
        if "pre_close" in quotes:
            reference = pd.to_numeric(quotes.pre_close[valid], errors="coerce")
        if "pct_chg" in quotes:
            pct = pd.to_numeric(quotes.pct_chg[valid], errors="coerce")
            reference = reference.where(reference > 0, close / (1 + pct / 100).where(pct > -100))
        # 无独立证据的旧行保留空值，遇到因子变化再复查。
        current = pd.DataFrame({"factor": factor, "reference": reference, "day": td})
        if not self.later.empty:
            current = pd.concat([current, self.later[~self.later.index.isin(current.index)]])
        self.later = current

    def message(self) -> str:
        return "；".join(
            f"{start}→{end} {len(codes)} 只（{', '.join(codes[:4])}）"
            for (start, end), codes in sorted(self.breaks.items())
        )

    def require_valid(self) -> None:
        if self.breaks:
            raise ValueError(f"复权连续性未确认，{self.message()}。跨日价格、指标和路径不可用，请显式同步复查。")


def audit_facts(dates: list[str], symbols: list[str] | None = None) -> Continuity:
    check = Continuity()
    for td in reversed(dates):
        path = _facts_path(td)
        if not path.is_file():
            check.later = pd.DataFrame()
            continue
        frame = pd.read_parquet(path)
        if symbols is not None:
            frame = frame[frame.ts_code.str[:6].isin(symbols)]
        check.observe(td, frame)
    return check


def _publish(frames: dict[str, pd.DataFrame]) -> None:
    """暂存通过检查的日截面。发布索引前，任一下载、校验或写入失败都不影响现有版本。"""
    if not frames:
        return
    index = _review_index()
    replacements = {}
    with TemporaryDirectory(dir=DATA_DIR) as tmp:
        for td, frame in frames.items():
            old = pd.read_parquet(_facts_path(td)).set_index("ts_code")
            updated = frame.set_index("ts_code")
            for col in ("open", "high", "low", "close", "pre_close", "pct_chg", "vol", "amount", "adj_factor"):
                if col not in old:
                    continue
                prior = old[col].dropna()
                new = pd.to_numeric(updated[col].reindex(prior.index), errors="coerce")
                lost = not np.isfinite(new).all()
                if col in ("open", "high", "low", "close", "adj_factor"):
                    lost |= bool((new <= 0).any())
                if lost:
                    raise ValueError(f"{td} 复查丢失原有 {col} 证据，未更新")
            staged = Path(tmp) / td
            atomic_write_parquet(frame, staged)
            replacements[td] = hashlib.sha256(staged.read_bytes()).hexdigest()
        index.parent.mkdir(exist_ok=True, mode=0o700)
        for td, digest in replacements.items():
            (Path(tmp) / td).replace(index.parent / f"{td}_{digest}.parquet")
        previous = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
        atomic_write_json(index, {**previous, **replacements})


def _repair(dates: list[str], check: Continuity, pending: dict[str, pd.DataFrame] | None = None) -> None:
    """同一轮重取冲突证券在整个请求窗口的原始行情和因子，避免把断点移到窗口内部。"""
    if not check.breaks:
        return
    codes = sorted({code for group in check.breaks.values() for code in group})
    parts = []
    by_code = len(codes) < len(dates)
    for key in codes if by_code else dates:
        params = ({"ts_code": key, "start_date": dates[0], "end_date": dates[-1]}
                  if by_code else {"trade_date": key})
        daily = _query("daily", params, RAW_FIELDS)
        factors = _query("adj_factor", params, FACTOR_FIELDS)
        fresh = daily.merge(factors, on=["ts_code", "trade_date"], how="outer", validate="one_to_one")
        if not fresh["ts_code" if by_code else "trade_date"].eq(key).all():
            raise ValueError(f"{key} 复查返回的日期或证券不符")
        parts.append(fresh[fresh.ts_code.isin(codes)])
    by_day = dict(iter(pd.concat(parts).groupby("trade_date")))
    checked = Continuity()
    updates = {}
    for td in reversed(dates):
        old = pending[td] if pending and td in pending else pd.read_parquet(_facts_path(td))
        selected = old.ts_code.isin(codes)
        if not selected.any():
            continue
        fresh = by_day.get(td, old.iloc[:0])
        if not fresh.empty:
            traded = fresh[fresh.close.notna()]
            prices = traded[["open", "high", "low", "close", "adj_factor"]].apply(pd.to_numeric, errors="coerce")
            if (not np.isfinite(prices).all().all() or (prices <= 0).any().any()
                    or (prices.high < prices[["open", "close", "low"]].max(axis=1)).any()
                    or (prices.low > prices[["open", "close"]].min(axis=1)).any()):
                raise ValueError(f"{td} 复查报价或因子异常，未更新")
        # 自动复查仅修复现有证券日的价格链。成交量额修订和新增行需另行显式刷新。
        replacement = old.copy()
        aligned = fresh.set_index("ts_code").reindex(old.loc[selected, "ts_code"])
        for col in ("open", "high", "low", "close", "pre_close", "pct_chg", "adj_factor"):
            if col not in replacement:
                replacement[col] = np.nan
            replacement.loc[selected, col] = aligned[col].to_numpy()
        checked.observe(td, replacement.loc[selected])
        updates[td] = replacement
    checked.require_valid()
    _publish(updates)


def latest_cached_session(sessions: list[date]) -> date | None:
    """只提示请求范围内最近的本地截面，实际覆盖仍由用户选择后重新核验。"""
    return next(
        (day for day in reversed(sessions) if _facts_path(day.strftime("%Y%m%d")).is_file()),
        None,
    )


def fetch_missing_facts(
    sessions: list[date], *, symbols: list[str] | None = None, on_progress: Callable[[int, int, str], None] | None = None,
) -> dict:
    """补缺后核对新旧截面的衔接，同口径复查失败不发布替代文件。"""
    fetched = 0
    for index, session in enumerate(sessions, 1):
        td = session.strftime("%Y%m%d")
        if not _facts_path(td).exists():
            _daily_evidence(td, refresh=False)
            fetched += 1
        if on_progress is not None:
            on_progress(index, len(sessions), session.isoformat())
    dates = [d.strftime("%Y%m%d") for d in sessions]
    _repair(dates, audit_facts(dates, symbols))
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
    if not path.exists():
        atomic_write_parquet(merged, path)
    else:
        merged.attrs["pending_review"] = True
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
    checked = Continuity()
    pending = {}
    for td, frame in reversed(list(zip(dates, frames, strict=True))):
        checked.observe(td, frame)
        if frame.attrs.pop("pending_review", False):
            pending[td] = frame
    if checked.breaks and not refresh:
        _repair(dates, checked, pending)
        frames = [pd.read_parquet(_facts_path(td)) for td in dates]
        return adjust_history(pd.concat(frames, ignore_index=True), dates[-1])
    checked.require_valid()
    _publish(pending)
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
        checked = Continuity()
        positions = np.flatnonzero(self.loaded)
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
            if idx + 1 < len(paths) and positions[idx + 1] != positions[idx] + 1:
                checked.later = pd.DataFrame()
            checked.observe(td, daily.loc[keep])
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

        checked.require_valid()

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
