"""研究程序的指数及 ETF 基准序列。仅显式同步访问 TuShare，不跨源或跨日填补。"""

import re
from datetime import date

import numpy as np
import pandas as pd

from kan.data import tushare
from kan.infra.log import redact_text
from kan.storage.paths import DATA_DIR, atomic_write_parquet

_KEYS = ["ts_code", "trade_date"]


def _validated(frame: pd.DataFrame, benchmark: str, field: str) -> pd.Series:
    if frame.empty or not frame.columns.is_unique or not {*_KEYS, field}.issubset(frame.columns):
        raise ValueError("无数据或缺少必要字段")
    if not frame.ts_code.astype(str).eq(benchmark).all():
        raise ValueError("返回的基准代码不符")
    dates = frame.trade_date.astype(str)
    if (dates.duplicated().any() or not dates.str.fullmatch(r"[0-9]{8}").all()
            or pd.to_datetime(dates, format="%Y%m%d", errors="coerce").isna().any()):
        raise ValueError("交易日无效或重复")
    prices = pd.to_numeric(frame[field], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    if not (np.isfinite(prices) & (prices > 0)).all():
        raise ValueError(f"基准 {field} 无效")
    return pd.Series(prices, index=dates, name=field)


def _fetch(benchmark: str, start: str, end: str, api: str, field: str) -> pd.Series:
    token, endpoint = tushare._resolve_config()
    if not token:
        raise ValueError("请先配置可用的行情来源")
    try:
        data, error = tushare._post_tushare_api(
            endpoint=endpoint, token=token, api_name=api,
            params={"ts_code": benchmark, "start_date": start, "end_date": end},
            fields=",".join([*_KEYS, field]), allow_transport_retries=False,
        )
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        raise ValueError(f"请求失败（{type(exc).__name__}）") from None
    if data is None:
        detail = error.msg.replace(token, "<redacted>") if error else "数据源未返回资料"
        raise ValueError(redact_text(detail))
    try:
        items = data.get("items") or []
        frame = pd.DataFrame(items, columns=data.get("fields") or [])
        truncated = any(int(data.get(key) or 0) > len(items) for key in ("count", "total"))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("返回数据格式错误") from None
    if data.get("has_more") not in (None, False, "false", "0") or truncated:
        raise ValueError("数据源返回结果可能被截断")
    prices = _validated(frame, benchmark, field)
    if prices.index.min() < start or prices.index.max() > end:
        raise ValueError("交易日超出请求范围")
    return prices


def index_closes(benchmark: str, sessions: list[date], *, sync: bool = False) -> np.ndarray:
    """按输入交易日逐日对齐，未覆盖日保留 NaN。同步仅补本机缺少的区间。"""
    if not re.fullmatch(r"[0-9]{6}\.(SH|SZ|BJ)", benchmark):
        raise ValueError("指数代码应为六位数字和交易所后缀")
    return _aligned("index_daily", "close", benchmark, sessions, sync=sync)


def _aligned(api: str, field: str, benchmark: str, sessions: list[date], *, sync: bool) -> np.ndarray:
    if not sessions:
        return np.empty(0, dtype=float)
    path = DATA_DIR / f"{api}_{benchmark}.parquet"
    dates = pd.Index([day.strftime("%Y%m%d") for day in sessions], name="trade_date")
    prices = pd.Series(dtype=float, name=field)
    if path.is_file():
        try:
            prices = _validated(pd.read_parquet(path), benchmark, field)
        except (OSError, ValueError, TypeError):
            if not sync:
                raise ValueError(f"本地 {api} {benchmark} 缓存无效，请重新同步") from None
    missing = dates.difference(prices.index)
    if sync and len(missing):
        start, end = missing.min(), missing.max()
        try:
            loaded = _fetch(benchmark, start, end, api, field)
            added = loaded.loc[loaded.index.isin(missing)]
            if added.empty:
                raise ValueError("所需交易日均无可用数据")
            prices = pd.concat([prices, added]).sort_index()
            saved = prices.rename_axis("trade_date").reset_index()
            saved["ts_code"] = benchmark
            atomic_write_parquet(saved[[*_KEYS, field]], path)
        except ValueError as exc:
            raise ValueError(f"{api} {benchmark} {start}–{end} 同步失败，{exc}") from None
    return prices.reindex(dates).to_numpy(dtype=float)

def benchmark_series(benchmark: str, sessions: list[date], *, sync: bool = False) -> dict[str, np.ndarray]:
    """独立核查各来源，与指数同代码的基金也不能读到指数的缓存。"""
    if not benchmark.startswith("ETF:"):
        return {"index_daily": index_closes(benchmark, sessions, sync=sync)}
    code = benchmark.removeprefix("ETF:")
    if not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code):
        raise ValueError("ETF 基准需使用 ETF:六位代码和交易所后缀")
    return {
        "fund_daily": _aligned("fund_daily", "close", code, sessions, sync=sync),
        "fund_adj": _aligned("fund_adj", "adj_factor", code, sessions, sync=sync),
    }


def benchmark_closes(benchmark: str, sessions: list[date], *, sync: bool = False) -> np.ndarray:
    """只用于跨日比值。基金按同日收盘乘复权因子，基日分母相消，不借用相邻日因子。"""
    data = benchmark_series(benchmark, sessions, sync=sync)
    if "index_daily" in data:
        return data["index_daily"]
    return (data["fund_daily"] * data["fund_adj"]).round(10)
