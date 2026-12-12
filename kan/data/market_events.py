"""按证券和交易日核对龙虎榜、游资明细和原价触及涨停价的事实。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from kan.data import ohlc_history, tushare
from kan.infra.log import redact_text
from kan.storage.paths import DATA_DIR, atomic_write_parquet

_SOURCES = {
    "top_list_seen": "top_list",
    "hm_detail_seen": "hm_detail",
    "limit_up_touched": "stk_limit",
}
_LIST_CAPS = {"top_list": 10_000, "hm_detail": 2_000}
_CODE = r"[0-9]{6}\.(?:SH|SZ|BJ)"


def _path(api: str, td: str) -> Path:
    return DATA_DIR / f"market_events_{api}_{td}.parquet"


def _check_day(frame: pd.DataFrame, td: str) -> None:
    if (
        frame.empty
        or not frame.columns.is_unique
        or not {"ts_code", "trade_date"} <= set(frame.columns)
    ):
        raise ValueError("截面为空或缺少证券代码、交易日")
    if not frame.trade_date.astype(str).eq(td).all():
        raise ValueError("截面交易日与请求不符")
    if not frame.ts_code.astype(str).str.fullmatch(_CODE).all():
        raise ValueError("截面证券代码无效")


def _traded(day: date, sync: bool) -> pd.DataFrame | None:
    """仅用同日成交量为正的原始报价，避免把外连接后的纯因子行计入分母。"""
    td = day.strftime("%Y%m%d")
    path = ohlc_history._facts_path(td)
    if not path.is_file():
        if not sync:
            return None
        ohlc_history.fetch_missing_facts([day])
    raw = pd.read_parquet(path)
    _check_day(raw, td)
    if "vol" not in raw or raw.ts_code.str[:6].duplicated().any():
        raise ValueError("原始日线缺少成交量或证券代码重复")
    volume = pd.to_numeric(raw.vol, errors="coerce")
    traded = raw.loc[np.isfinite(volume) & volume.gt(0)].set_index("ts_code")
    if traded.empty:
        raise ValueError("原始日线没有有效成交记录")
    return traded


def _snapshot(frame: pd.DataFrame, api: str, td: str, *, require_down: bool = False) -> pd.DataFrame:
    if api == "suspend_d":
        if not {"trade_date", "ts_code", "suspend_type"} <= set(frame.columns):
            raise ValueError("停复牌截面缺少日期、代码或类型")
        # 没有停牌记录也应能区分已取数与缺失；空截面必须保留请求日期。
        if not frame.empty:
            _check_day(frame, td)
        elif frame.attrs.get("trade_date") != td:
            raise ValueError("空停牌截面缺少对应交易日")
        if len(frame) >= 5000 or not frame.suspend_type.isin(("S", "R")).all():
            raise ValueError("停复牌截面达到上限或类型无效")
        return frame[["trade_date", "ts_code", "suspend_type"]]
    _check_day(frame, td)
    if api in _LIST_CAPS:
        # 必须先核对原始行数再去重，避免同一证券多种原因或席位遮住截断。
        if len(frame) >= _LIST_CAPS[api]:
            raise ValueError("榜单达到单次返回上限，无法确认完整性")
        return frame[["trade_date", "ts_code"]].drop_duplicates(subset="ts_code", ignore_index=True)
    if "up_limit" not in frame or frame.ts_code.duplicated().any():
        raise ValueError("涨停价截面缺少 up_limit 或证券代码重复")
    limits = frame[["trade_date", "ts_code", "up_limit"]].copy()
    limits["up_limit"] = pd.to_numeric(limits.up_limit, errors="coerce")
    if not (np.isfinite(limits.up_limit) & limits.up_limit.gt(0)).any():
        raise ValueError("截面没有有效涨停价")
    if require_down:
        if "down_limit" not in frame:
            raise ValueError("成交约束还需要跌停价")
        limits["down_limit"] = pd.to_numeric(frame.down_limit, errors="coerce")
        if not (np.isfinite(limits.down_limit) & limits.down_limit.gt(0)).any():
            raise ValueError("截面没有有效跌停价")
    return limits


def _read_or_sync(api: str, td: str, sync: bool, *, require_down: bool = False) -> pd.DataFrame | None:
    path = _path(api, td)
    if path.is_file():
        try:
            return _snapshot(pd.read_parquet(path), api, td, require_down=require_down)
        except (OSError, ValueError, TypeError):
            # 损坏或错日的文件不能证明未上榜；成功核验新资料后才替换。
            if not sync:
                return None
    if not sync:
        return None

    token, endpoint = tushare._resolve_config()
    if not token:
        raise ValueError("请先配置可用的行情来源")
    fields = "trade_date,ts_code"
    if api == "stk_limit":
        fields += ",up_limit,down_limit" if require_down else ",up_limit"
    elif api == "suspend_d":
        fields += ",suspend_type"
    data, error = tushare._post_tushare_api(
        endpoint=endpoint,
        token=token,
        api_name=api,
        params={"trade_date": td},
        fields=fields,
        allow_transport_retries=False,
    )
    if data is None:
        raise ValueError(error.msg if error else "数据源未返回资料")
    items = data.get("items") or []
    if api == "suspend_d" and not isinstance(data.get("items"), list):
        raise ValueError("停复牌截面缺少明细")
    if (api in _LIST_CAPS or api == "suspend_d") and (
        data.get("has_more") not in (None, False, "false", "0")
        or any(int(data.get(key) or 0) > len(items) for key in ("count", "total"))
    ):
        raise ValueError("榜单可能被截断，无法确认完整性")
    raw = pd.DataFrame(items, columns=data.get("fields") or [])
    if api == "suspend_d":
        raw.attrs["trade_date"] = td
    frame = _snapshot(raw, api, td, require_down=require_down)
    atomic_write_parquet(frame, path)
    return frame


def exact_market_events(
    day: date,
    columns: set[str],
    *,
    sync: bool = False,
) -> pd.DataFrame | None:
    """只读本机同日资料。显式同步时独立保留各源成功结果，并报告未完成的来源。"""
    if not columns:
        return None
    if columns - _SOURCES.keys():
        raise ValueError("未知市场事件字段")
    td = day.strftime("%Y%m%d")
    try:
        traded = _traded(day, sync)
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        if sync:
            raise ValueError(f"{day} 原始日线不可用，{redact_text(str(exc))}") from exc
        return None
    if traded is None:
        return None

    output = pd.DataFrame({"symbol": traded.index.str[:6]})
    failures = []
    for column, api in _SOURCES.items():
        if column not in columns:
            continue
        output[column] = np.nan
        try:
            if api == "stk_limit" and "high" not in traded:
                raise ValueError("原始日线缺少最高价")
            snapshot = _read_or_sync(api, td, sync)
            if snapshot is None:
                continue
            if api in _LIST_CAPS:
                output[column] = traded.index.isin(snapshot.ts_code).astype(float)
            else:
                # 逐股比对原价，同日无涨停价的证券（含截面未返回者）保持未知。
                high = pd.to_numeric(traded.high, errors="coerce")
                limit = snapshot.set_index("ts_code").up_limit.reindex(traded.index)
                valid = np.isfinite(high) & high.gt(0) & np.isfinite(limit) & limit.gt(0)
                output[column] = high.ge(limit).astype(float).where(valid).to_numpy()
        except (OSError, TypeError, ValueError, RuntimeError) as exc:
            if sync:
                failures.append(f"{api} {redact_text(str(exc))}")
    if failures:
        raise ValueError(f"{day} 市场事件资料不足，" + "；".join(failures))
    return output
