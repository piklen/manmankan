"""按观测日读取 TuShare 筹码估计。旧截面可复核已返回的行，不能证明覆盖全市场。"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from kan.infra.log import debug_log
from kan.infra.numeric import to_numeric_checked
from kan.storage.paths import DATA_DIR, atomic_write_parquet, ensure_dirs

if TYPE_CHECKING:
    import pandas as pd

# ── 筹码截面标准 schema ──────────────────────────────────────────────
# 出口必须经 _normalize_chip 归一化 · 新增列追加到 CHIP_OPTIONAL。
CHIP_REQUIRED = ["symbol"]
CHIP_OPTIONAL = [
    "trade_date",
    "winner_rate",   # 获利盘比例 (%)
    "cost_5pct",     # 5 分位成本 (低位筹码)
    "cost_15pct",
    "cost_50pct",    # 50 分位成本 (中位筹码)
    "cost_85pct",
    "cost_95pct",    # 95 分位成本 (高位筹码)
    "weight_avg",    # 加权平均成本
    "_source",
]
CHIP_COLUMNS = CHIP_REQUIRED + CHIP_OPTIONAL
_CHIP_NUMERIC = ["winner_rate", "cost_5pct", "cost_15pct", "cost_50pct", "cost_85pct", "cost_95pct", "weight_avg"]

_SYMBOL_PATTERN = re.compile(r"^\d{6}$")
_TRADE_DATE_PATTERN = re.compile(r"^\d{8}$")

_CHIP_TTL = 6 * 3600
"""最新交易日截面 mtime TTL (同 moneyflow) · 历史交易日截面固定 · 永鲜。"""
_CHIP_SOURCE = "tushare_cyq"
_TUSHARE_CYQ_FIELDS = "ts_code,trade_date,winner_rate,cost_5pct,cost_15pct,cost_50pct,cost_85pct,cost_95pct,weight_avg"


# ── 归一化 ───────────────────────────────────────────────────────────

def _normalize_chip(df: pd.DataFrame, source: str = _CHIP_SOURCE) -> pd.DataFrame:
    """补缺列 + symbol 规范 + 数值清洗 + _source 标注 (仿 moneyflow._normalize_moneyflow)。

    截面无时序 · 不排序 · 按 symbol 去重 · 过滤非 6 位代码 (脏数据防御)。
    """
    import pandas as pd

    for col in CHIP_REQUIRED:
        if col not in df.columns:
            raise ValueError(f"数据缺少必需列: {col}")
    for col in CHIP_OPTIONAL:
        if col not in df.columns:
            df[col] = source if col == "_source" else float("nan")

    df = df[CHIP_COLUMNS].copy()
    df["symbol"] = df["symbol"].astype(str).str.strip()
    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce").dt.date
    for col in _CHIP_NUMERIC:
        df[col], _bad = to_numeric_checked(df[col])
    df["_source"] = source

    df = df[df["symbol"].str.match(_SYMBOL_PATTERN, na=False)]
    df = df.drop_duplicates(subset=["symbol"], keep="first").reset_index(drop=True)
    return df


# ── 通用工具 (仿 moneyflow) ──────────────────────────────────────────

def _validate_trade_date(trade_date: str) -> str:
    if not isinstance(trade_date, str) or not _TRADE_DATE_PATTERN.match(trade_date):
        raise ValueError(f"非法交易日: {trade_date!r} · 应为 8 位 YYYYMMDD")
    return trade_date


def _latest_trade_date_str() -> str:
    from kan.core.trading_calendar import latest_trade_date
    return latest_trade_date().strftime("%Y%m%d")


def _cache_path(trade_date: str) -> Path:
    trade_date = _validate_trade_date(trade_date)
    return DATA_DIR / f"chip_{trade_date}.parquet"


def _cache_fresh(path: Path, trade_date: str) -> bool:
    """截面缓存判鲜:历史交易日永鲜 · 最新交易日 mtime TTL (同 moneyflow)。"""
    if not path.exists():
        return False
    try:
        td = datetime.strptime(trade_date, "%Y%m%d").date()
    except ValueError:
        return False
    from kan.core.trading_calendar import latest_trade_date
    if td < latest_trade_date():
        return True
    return (time.time() - path.stat().st_mtime) < _CHIP_TTL


def _load_cache(path: Path) -> pd.DataFrame | None:
    import pandas as pd
    try:
        return pd.read_parquet(path)
    except Exception as e:
        debug_log(__name__, f"_load_cache({path.name})", e)
        return None


def _empty_df() -> pd.DataFrame:
    import pandas as pd
    return pd.DataFrame(columns=CHIP_COLUMNS)


def _filter_symbols(df: pd.DataFrame, symbols: list[str] | None) -> pd.DataFrame:
    if symbols is None:
        return df
    wanted = {str(s) for s in symbols}
    return df[df["symbol"].isin(wanted)].reset_index(drop=True)


def _pages(api: str, params: dict, fields: str) -> tuple[pd.DataFrame | None, str]:
    """按实际收到的条数推进，分页无进展、重复页、错日都不能当成完整截面。"""
    import pandas as pd

    from kan.data.tushare import _post_tushare_api, _resolve_config, is_tushare_permission_denied
    from kan.infra import circuit_breaker

    token, endpoint = _resolve_config()
    if not token:
        return None, "unconfigured"
    breaker = circuit_breaker.get_breaker()
    if breaker.is_down("tushare_cyq"):
        return None, "unavailable"
    pages = []
    offset = 0
    key = "ts_code" if api == "cyq_perf" else "price"
    seen: set = set()
    while True:
        data, err = _post_tushare_api(
            endpoint=endpoint, token=token, api_name=api, fields=fields,
            params={**params, "offset": offset, "limit": 3000},
        )
        if data is None:
            if err and is_tushare_permission_denied(err.code, err.msg):
                return None, "permission_denied"
            breaker.record("tushare_cyq", ok=False)
            return None, "truncated" if pages else "unavailable"
        more = data.get("has_more")
        items = data.get("items") or []
        if not items:
            if more or not pages:
                return None, "truncated" if pages or more else "missing"
            break
        if len(items) >= 6000 and more is not True:
            return None, "truncated"
        try:
            page = pd.DataFrame(items, columns=data.get("fields"))
        except (ValueError, TypeError):
            return None, "invalid"
        if (not set(fields.split(",")) <= set(page) or not page.columns.is_unique
                or not page.trade_date.astype(str).eq(params["trade_date"]).all()
                or ("ts_code" in params and not page.ts_code.eq(params["ts_code"]).all())):
            return None, "invalid"
        if page[key].duplicated().any() or not seen.isdisjoint(page[key]):
            return None, "truncated" if pages else "duplicate"
        seen.update(page[key])
        pages.append(page)
        offset += len(page)
        if more is False or (more is not True and len(page) < 3000):
            break
    breaker.record("tushare_cyq", ok=True)
    return pd.concat(pages, ignore_index=True), "complete" if more is False else "unknown"


def chip_snapshot(td: str, *, sync: bool, force: bool = False) -> tuple[pd.DataFrame | None, str]:
    """严格按日读取。预检不会查询日历、凭证或网络，失败不覆盖上次成功的截面。"""
    path = _cache_path(td)
    cached = _load_cache(path) if path.is_file() else None
    if path.is_file() and not force:
        if (cached is not None and not cached.empty and {"symbol", "trade_date"} <= set(cached)
                and not cached.symbol.duplicated().any()
                and cached.trade_date.astype(str).str.replace("-", "").eq(td).all()):
            state = cached.attrs.get("coverage", "unknown")
            if state in ("complete", "unknown") and (not sync or state == "complete"):
                cached.attrs["snapshot_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                return cached, state
            if not sync:
                return None, state
        elif not sync:
            return None, "invalid"
    if not sync:
        return None, "missing"
    frame, status = _pages("cyq_perf", {"trade_date": td}, _TUSHARE_CYQ_FIELDS)
    if frame is None:
        return None, status
    from kan.data.tushare import _strip_ts_suffix

    frame["symbol"] = frame.ts_code.map(_strip_ts_suffix)
    daily = _normalize_chip(frame)
    if len(daily) != len(frame):
        return None, "invalid"
    if cached is not None and "symbol" in cached and not cached.symbol.duplicated().any():
        if not cached.symbol.isin(daily.symbol).all():
            return None, "truncated"
        # 同一观测日的估计也可能被修订。只比较共同字段，新增分位不算改值。
        fields = [f for f in _CHIP_NUMERIC if f in cached]
        old = cached.set_index("symbol")[fields]
        new = daily.set_index("symbol").loc[old.index, fields]
        if (old.notna() & new.isna()).any().any():
            return None, "truncated"
        changed = int((old.notna() & old.ne(new)).any(axis=1).sum())
        if changed:
            previous = hashlib.sha256(path.read_bytes()).hexdigest()
            archive = DATA_DIR / "chip_history" / f"{td}_{previous}.parquet"
            archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not archive.exists():
                archive.hardlink_to(path)
            daily.attrs.update(previous_sha256=previous, revised_rows=changed)
        elif cached.attrs.get("previous_sha256"):
            daily.attrs.update(previous_sha256=cached.attrs["previous_sha256"],
                               revised_rows=cached.attrs["revised_rows"])
    daily.attrs["coverage"] = status
    atomic_write_parquet(daily, path)
    daily.attrs["snapshot_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return daily, status


def distribution_issue(symbol: str, td: str, *, sync: bool) -> str | None:
    """明细只用于核验。按各价位百分数精度累加误差，不重估或归一化。"""
    import numpy as np
    import pandas as pd

    from kan.data.tushare import _normalize_symbol_to_ts

    code = _normalize_symbol_to_ts(symbol)
    path = DATA_DIR / f"cyq_chips_{code}_{td}.parquet"
    if path.is_file():
        frame = pd.read_parquet(path)
        if not {"ts_code", "trade_date", "percent", "price"} <= set(frame):
            return "invalid"
    elif sync:
        frame, state = _pages("cyq_chips", {"ts_code": code, "trade_date": td}, "ts_code,trade_date,price,percent")
        if frame is None or state != "complete":
            return state
        atomic_write_parquet(frame, path)
    else:
        return "missing"
    if (frame.empty or not frame.ts_code.eq(code).all() or not frame.trade_date.astype(str).eq(td).all()
            or frame.price.duplicated().any()):
        return "invalid"
    weights = pd.to_numeric(frame.percent, errors="coerce")
    total = weights.sum()
    if not np.isfinite(weights).all() or (weights < 0).any() or abs(total - 100) > .005 * len(frame) + 1e-8:
        return f"invalid_weight_sum={total:.4f}%"
    return None


def fetch_chip(
    trade_date: str | None = None, symbols: list[str] | None = None, force: bool = False,
) -> pd.DataFrame:
    """按日拉取 cyq_perf。单股查询和研究程序共享分页、日期校验与原始截面。"""
    td = _validate_trade_date(trade_date or _latest_trade_date_str())
    ensure_dirs()
    refresh = force or not _cache_fresh(_cache_path(td), td)
    frame, _ = chip_snapshot(td, sync=refresh, force=refresh)
    return _filter_symbols(frame, symbols) if frame is not None else _empty_df()
