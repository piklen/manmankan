"""研究程序的基准指数收盘价。仅显式同步访问 TuShare，不跨源或跨日填补。"""

import re
from datetime import date

import numpy as np
import pandas as pd

from kan.data import tushare
from kan.infra.log import redact_text
from kan.storage.paths import DATA_DIR, atomic_write_parquet

_FIELDS = ["ts_code", "trade_date", "close"]


def _validated(frame: pd.DataFrame, benchmark: str) -> pd.Series:
    if frame.empty or not frame.columns.is_unique or not set(_FIELDS).issubset(frame.columns):
        raise ValueError("无数据或缺少必要字段")
    if not frame.ts_code.astype(str).eq(benchmark).all():
        raise ValueError("返回的指数代码不符")
    dates = frame.trade_date.astype(str)
    if (dates.duplicated().any() or not dates.str.fullmatch(r"[0-9]{8}").all()
            or pd.to_datetime(dates, format="%Y%m%d", errors="coerce").isna().any()):
        raise ValueError("交易日无效或重复")
    prices = pd.to_numeric(frame.close, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    if not (np.isfinite(prices) & (prices > 0)).all():
        raise ValueError("指数收盘价无效")
    return pd.Series(prices, index=dates, name="close")


def _fetch(benchmark: str, start: str, end: str) -> pd.Series:
    token, endpoint = tushare._resolve_config()
    if not token:
        raise ValueError("请先配置可用的行情来源")
    try:
        data, error = tushare._post_tushare_api(
            endpoint=endpoint, token=token, api_name="index_daily",
            params={"ts_code": benchmark, "start_date": start, "end_date": end},
            fields=",".join(_FIELDS), allow_transport_retries=False,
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
    prices = _validated(frame, benchmark)
    if prices.index.min() < start or prices.index.max() > end:
        raise ValueError("交易日超出请求范围")
    return prices


def index_closes(benchmark: str, sessions: list[date], *, sync: bool = False) -> np.ndarray:
    """按输入交易日逐日对齐，未覆盖日保留 NaN。同步仅补本机缺少的区间。"""
    if not re.fullmatch(r"[0-9]{6}\.(SH|SZ|BJ)", benchmark):
        raise ValueError("指数代码应为六位数字和交易所后缀")
    if not sessions:
        return np.empty(0, dtype=float)
    path = DATA_DIR / f"index_daily_{benchmark}.parquet"
    dates = pd.Index([day.strftime("%Y%m%d") for day in sessions], name="trade_date")
    prices = pd.Series(dtype=float, name="close")
    if path.is_file():
        try:
            prices = _validated(pd.read_parquet(path), benchmark)
        except (OSError, ValueError, TypeError):
            if not sync:
                raise ValueError(f"本地指数 {benchmark} 收盘价缓存无效，请重新同步") from None
    missing = dates.difference(prices.index)
    if sync and len(missing):
        start, end = missing.min(), missing.max()
        try:
            loaded = _fetch(benchmark, start, end)
            added = loaded.loc[loaded.index.isin(missing)]
            if added.empty:
                raise ValueError("所需交易日均无收盘价")
            prices = pd.concat([prices, added]).sort_index()
            saved = prices.rename_axis("trade_date").reset_index()
            saved["ts_code"] = benchmark
            atomic_write_parquet(saved[_FIELDS], path)
        except ValueError as exc:
            raise ValueError(f"index_daily {benchmark} {start}–{end} 同步失败，{exc}") from None
    return prices.reindex(dates).to_numpy(dtype=float)
