"""日线研究：同一条件计算当前匹配、历史事件和未来实际分布。

研究定义与摘要放 SQLite；完整事件及本次行情放 Parquet。页面分页读事件，
点击图证读取当次封存数据，不把更新后的行情冒充旧研究。
"""

from __future__ import annotations

import math
import operator
from bisect import bisect_left
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal, cast, overload
from uuid import uuid4
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from kan.core.price_structure import calculate_structure
from kan.core.returns import (
    change_pct,
    rolling_max_drawdown,
    rolling_positive_segments,
    rolling_return_ex_top,
    rolling_returns,
    rolling_segment_returns,
)
from kan.core.streaks import streak_counts
from kan.core.swings import price_relation, scan_swings
from kan.domain.market_study import (
    EVENT_FIELDS,
    SECONDARY_PARAMETERS,
    STRUCTURE_FIELDS,
    MetricSpec,
    StudyBar,
    StudyBin,
    StudyCheck,
    StudyCondition,
    StudyCoverage,
    StudyDiff,
    StudyDistribution,
    StudyEvent,
    StudyEventPage,
    StudyEvidence,
    StudyField,
    StudyMatch,
    StudyQuery,
    StudyReference,
    StudyResult,
    StudySummary,
    SwingEvidence,
    SwingLeg,
    SwingPivot,
    metric_key,
)
from kan.storage import paths, workspace_db

_INDEX = "market_studies:index"
_STUDY = "market_studies:study:"
_RUN = "market_studies:run:"
_OPS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le, "eq": operator.eq}
_STREAKS = {"up_days", "down_days", "bull_days", "bear_days", "joint_up_days"}
_PREVIOUS_STREAKS = {"previous_up_days", "previous_down_days"}
_SWING_FIELDS = {"swing_structure", "swing_direction", "swing_count"}
_PRICE_COLUMNS = ["open", "high", "low", "close"]
_MARKET_COLUMNS = {
    "market_cap_yi": "total_mv",
    "turnover_rate": "turnover_rate",
    "turnover_sum_pct": "turnover_rate",
    "turnover_mean_pct": "turnover_rate",
    "turnover_max_pct": "turnover_rate",
    "free_turnover_rate": "turnover_rate_f",
    "free_turnover_mean_pct": "turnover_rate_f",
    "free_turnover_max_pct": "turnover_rate_f",
    "top_list_days": "top_list_seen",
    "hm_detail_days": "hm_detail_seen",
    "limit_up_touch_days": "limit_up_touched",
}
_EVENT_COLUMNS = {_MARKET_COLUMNS[field] for field in EVENT_FIELDS}
_MARKET_SOURCES = set(_MARKET_COLUMNS.values())

FIELD_CATALOG: list[dict[str, object]] = [
    {"field": field, "label": label, "unit": unit, "window": window, "definition": definition,
     **({"secondary": SECONDARY_PARAMETERS[field]} if field in SECONDARY_PARAMETERS else {}),
     **({"min_window": 1 if field in EVENT_FIELDS else 3 if field == "return_ex_top2_pct" else 2} if window else {})}
    for field, label, unit, window, definition in [
        ("change_pct", "收盘涨跌", "%", False, "当日收盘相对前一市场交易日收盘的变化"),
        ("gap_pct", "开盘涨跌", "%", False, "当日开盘相对前一市场交易日收盘的变化"),
        ("body_pct", "日内实体涨跌", "%", False, "当日收盘相对当日开盘的变化"),
        ("return_pct", "区间涨跌", "%", True, "当前收盘相对 N 个市场交易日前收盘的变化"),
        ("min_segment_return_pct", "三段中最低涨跌幅", "%", True, "最近三个相邻且不重叠的 N 日区间中最低的收盘涨跌幅，需 3N+1 个完整收盘"),
        ("ma_close", "收盘均线", "元", True, "含当日在内最近 N 日同基准收盘均价"),
        ("ma_spread_pct", "均线差", "%", True, "最近 N 日收盘均价相对 M 日收盘均价的偏离，正数表示第一条线在上方"),
        ("ma_change_pct", "均线变化", "%", True, "最近 N 日收盘均价相对 M 个市场交易日前同一均线的变化"),
        ("positive_segments", "上涨区间数", "段", True, "从截止日向前分成 M 段，每段 N 个交易日，计算其中严格上涨的段数，需 NM+1 个完整收盘"),
        ("past_return_pct", "前期区间涨跌", "%", True, "将区间截止日往前移 M 个市场交易日，计算截至该日的 N 日涨跌幅"),
        ("return_ex_top_pct", "剔除最高若干日后的涨跌幅", "%", True, "最近 N 日按单日涨跌幅从高到低剔除 M 日，其余日复合计算，需 N+1 个完整收盘"),
        ("ma_bias_pct", "收盘价均线偏离率", "%", True, "收盘价与最近 N 个收盘价算术均值之差除以该均值，含当日，需 N 个完整收盘"),
        ("return_ex_top2_pct", "剔除涨幅最大两日后的涨跌幅", "%", True, "最近 N 日按每日涨跌幅从高到低剔除两日，其余日收益复合计算；N 至少为 3，需 N+1 个完整收盘"),
        ("max_drawdown_pct", "区间最大回撤", "%", True, "最近 N 次收盘变化中从窗口内先前收盘高点到其后收盘低点的最大跌幅，输出非正值，需 N+1 个完整收盘"),
        ("position", "区间位置", "%", True, "收盘在最近 N 日最低价到最高价之间的位置"),
        ("low_age", "低点距今", "交易日", True, "最近 N 日最低价最后一次出现距今的交易日数"),
        ("up_days", "连续收盘上涨", "天", False, "严格 close > previous close；平盘与缺行中断"),
        ("down_days", "连续收盘下跌", "天", False, "严格 close < previous close；平盘与缺行中断"),
        ("bull_days", "连续阳线", "天", False, "严格 close > open；十字与缺行中断"),
        ("bear_days", "连续阴线", "天", False, "严格 close < open；十字与缺行中断"),
        ("joint_up_days", "连续收阳且上涨", "天", False, "每天同时 close > open 且 close > previous close"),
        ("previous_down_days", "紧邻前一跌段", "天", False, "仅当前收盘上涨段前紧接的下跌天数；平盘、缺行不跨越，段长可能只有下界"),
        ("previous_up_days", "紧邻前一涨段", "天", False, "仅当前收盘下跌段前紧接的上涨天数；平盘、缺行不跨越，段长可能只有下界"),
        ("rising_days", "区间上涨天数", "天", True, "最近 N 个市场交易日中收盘高于前日的天数；需 N+1 个完整收盘，平盘不计"),
        ("falling_days", "区间下跌天数", "天", True, "最近 N 个市场交易日中收盘低于前日的天数；需 N+1 个完整收盘，平盘不计"),
        ("bull_count", "区间阳线数", "根", True, "最近 N 根完整日线中 close > open 的根数；十字线不计"),
        ("bear_count", "区间阴线数", "根", True, "最近 N 根完整日线中 close < open 的根数；十字线不计"),
        ("candle_balance", "阳阴线数量差", "根", True, "最近 N 根完整日线的阳线数减阴线数；大于 0 表示阳线更多"),
        ("trend_slope", "趋势斜率", "%/交易日", True, "最近 N 次收盘变化的对数价格线性回归斜率，转换为每日百分比；需 N+1 个完整收盘"),
        ("trend_efficiency", "趋势效率", "", True, "最近 N 次收盘变化：首尾净位移绝对值 / 每日位移绝对值之和；0–1，全程平价为 0，不表示收益概率"),
        ("swing_structure", "波段结构", "", True, "窗口内最近两组已确认高低点：均抬高=1、均降低=-1、关系混合=0；高低点不足为未知"),
        ("swing_direction", "当前波段方向", "", True, "收盘反向幅度达到阈值后确认转折：当前上行=1、下行=-1、尚未形成=0；最新段未完成"),
        ("swing_count", "已完成波段数", "段", True, "窗口内相邻已确认转折点之间的段数；首段边界锚点和最新未完成段不计"),
        ("market_cap_yi", "总市值", "亿元", False, "当日总市值，按同日 daily_basic 的 total_mv（万元）除以 10000"),
        ("turnover_rate", "当日换手率", "%", False, "同一交易日 daily_basic 的换手率，按百分数表示"),
        ("turnover_sum_pct", "区间换手率合计", "%", True, "含当日的最近 N 个交易日换手率之和，须逐日具备有效行情和换手率"),
        ("turnover_mean_pct", "区间平均换手率", "%", True, "含当日的最近 N 个交易日换手率的算术平均，须逐日具备有效行情和换手率"),
        ("amount_yi", "当日成交额", "亿元", False, "当日原始日线成交额，千元换算为亿元"),
        ("amount_mean_yi", "日均成交额", "亿元", True, "最近 N 日成交额的算术平均，含当日"),
        ("amount_peak_ratio", "成交额峰值比", "倍", True, "最近 N 日成交额最大值与中位数之比"),
        ("volume_mean_ratio", "相邻区间均量比", "倍", True, "最近 N 日均量除以紧邻此前 M 日均量，两个窗口不重叠"),
        ("amount_mean_ratio", "相邻区间均额比", "倍", True, "最近 N 日均额除以紧邻此前 M 日均额，两个窗口不重叠"),
        ("up_down_volume_ratio", "涨跌日均量比", "倍", True, "最近 N 次收盘变化中上涨日均量除以下跌日均量，平盘不计，两组均须有样本"),
        ("ma_gap_abs_pct", "均线绝对间距", "%", True, "N 日与 M 日均线之差的绝对值占 M 日均线的百分比"),
        ("prior_high_gap_pct", "较此前最高价", "%", True, "当日收盘相对之前 N 日最高价的变化，最高价窗口不含当日"),
        ("high_distance_pct", "较区间最高价", "%", True, "收盘相对含当日的最近 N 日最高价的变化"),
        ("low_distance_pct", "较区间最低价", "%", True, "收盘相对含当日的最近 N 日最低价的变化"),
        ("higher_high_days", "高点抬高天数", "天", True, "最近 N 次日线变化中最高价严格高于前日的天数"),
        ("higher_low_days", "低点抬高天数", "天", True, "最近 N 次日线变化中最低价严格高于前日的天数"),
        ("range_pct", "区间振幅", "%", True, "最近 N 日最高价与最低价之差占最低价的百分比"),
        ("volatility_pct", "日收益波动率", "%", True, "最近 N 次收盘涨跌幅的样本标准差，未年化"),
        ("volume_ratio", "成交量相对前期", "倍", True, "当日成交量 / 此前 N 日平均成交量，不含当日"),
        ("turnover_max_pct", "最高换手率", "%", True, "最近 N 个交易日的普通换手率最大值"),
        ("free_turnover_rate", "当日自由流通换手率", "%", False, "同日 daily_basic 的 turnover_rate_f，不使用普通换手率填补"),
        ("free_turnover_mean_pct", "日均自由流通换手率", "%", True, "最近 N 个交易日的自由流通换手率算术平均"),
        ("free_turnover_max_pct", "最高自由流通换手率", "%", True, "最近 N 个交易日的自由流通换手率最大值"),
        ("top_list_days", "龙虎榜上榜天数", "天", True, "最近 N 个交易日有龙虎榜记录的天数，同日只计一次"),
        ("hm_detail_days", "游资明细记录天数", "天", True, "最近 N 个交易日有公开游资明细的天数，零记录不能证明无人参与"),
        ("limit_up_touch_days", "盘中触及涨停天数", "天", True, "最近 N 个交易日中，当日原始最高价不低于同日涨停价的天数，缺失涨停价时未知"),
        ("shape_distance", "与参照形态的距离", "百分点", True, "两段 N 日收盘按各自首日归一为100后，逐日差的均方根；事后形态距离，不是推荐评分"),
    ]
]


def refresh_market_directory(*, include_list: bool = True, force: bool = False) -> None:
    """仅在用户明确更新市场资料时联网；没有数据连接时保留离线补缺能力。"""
    from kan.data.industry_map import fetch_sw_l1_map
    from kan.data.tushare import _resolve_config
    from kan.data.universe import fetch_all_stocks

    if not _resolve_config()[0]:
        return
    if include_list:
        fetch_all_stocks(force=force)
    fetch_sw_l1_map(force=force)


def resolve_study_members(universe: str, codes: list[str]) -> list[tuple[str, str]]:
    from kan.storage.watchlist_names import load_local_stock_names

    if universe == "all":
        from kan.data.universe import load_cached_stocks

        members = load_cached_stocks(require_complete=True)
        if not members:
            raise ValueError("本机缺少完整上市股票名单，请在数据页配置来源并更新全市场数据。")
        return list(dict(members).items())
    if universe == "personal":
        from kan.storage.positions import load_positions
        from kan.storage.watchlist import load_watchlist

        pairs = [(item.symbol, item.name) for item in load_watchlist().stocks]
        pairs.extend((item.symbol, item.name) for item in load_positions().positions)
        pairs.extend((item.symbol, item.name) for group in workspace_db.list_candidate_lists() for item in group.candidates if item.status.value != "rejected")
        return list(dict(pairs).items())
    names = load_local_stock_names()
    return [(code, names.get(code, code)) for code in codes]


def resolve_market_calendar(as_of: date | None = None, *, cache_only: bool = False) -> tuple[list[date], date]:
    from kan.core.trading_calendar import get_trade_dates, latest_trade_date

    sessions = sorted(get_trade_dates(cache_only=True) if cache_only else get_trade_dates())
    if cache_only and not sessions:
        raise ValueError("本机缺少有效交易日历，请在数据页更新行情，或在实际运行时明确启用同步。预检不支持同步。")
    if not sessions:
        raise ValueError("无法取得交易日历；请检查数据连接后重试，研究不会用自然日替代交易日")
    latest = latest_trade_date(datetime.now(ZoneInfo("Asia/Shanghai")))
    as_of = as_of or latest
    if as_of > latest or as_of not in sessions:
        raise ValueError("截止日必须是已完成收盘的市场交易日")
    return sessions, as_of


def _number(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


class CachedHistoryUnavailableError(ValueError):
    """所选证券在查询范围内没有可用日线。"""


def normalize_history_dates(values: pd.Series) -> pd.Series:
    """日期列只解析一次；原生 date 必须整列验证，不能只信任第一行。"""
    if pd.api.types.is_datetime64_any_dtype(values.dtype):
        return values.dt.date
    if pd.api.types.infer_dtype(values, skipna=True) == "date":
        return values
    return pd.to_datetime(values).dt.date


def _valid_prices(prices: np.ndarray) -> np.ndarray:
    """对逐股日线和全市场截面使用相同的 OHLC 校验，最后一维为开高低收。"""
    return (
        np.isfinite(prices).all(axis=-1) & (prices > 0).all(axis=-1)
        & (prices[..., 1] >= prices[..., [0, 2, 3]].max(axis=-1))
        & (prices[..., 2] <= prices[..., [0, 1, 3]].min(axis=-1))
    )


def prepare_history(frame: pd.DataFrame, sessions: list[date], *, through_cutoff: bool = False) -> pd.DataFrame:
    if "date" not in frame:
        raise ValueError("本地日线缺少日期列，请更新对应股票行情后重试")
    dates = normalize_history_dates(frame["date"])
    if through_cutoff:
        # 只验证截止日前的行情。保留全部已知连续段，并跳过首根行情之前的市场日。
        included = dates <= sessions[-1]
        if not included.all():
            frame, dates = frame.loc[included], dates.loc[included]
        if dates.empty:
            raise CachedHistoryUnavailableError("截止日前没有本地行情")
        sessions = sessions[bisect_left(sessions, dates.min()):]
    if dates.duplicated().any():
        raise ValueError("本地日线存在重复交易日，请更新对应股票行情后重试")
    # set_index 已建立独立工作帧，无需在它之前再复制整份行情。
    frame = frame.set_index("date")
    frame.index = pd.Index(dates, name="date")
    frame = frame.reindex(sessions)
    for column in [*_PRICE_COLUMNS, "volume"]:
        if column not in frame:
            frame[column] = np.nan
        elif not pd.api.types.is_numeric_dtype(frame[column].dtype):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    # 同一外部数据边界校验一次，避免每只股票重复构造多组临时 Series。
    prices = frame[_PRICE_COLUMNS].to_numpy(dtype=float, na_value=np.nan)
    valid = _valid_prices(prices)
    if not valid.all():
        frame.loc[~valid, _PRICE_COLUMNS] = np.nan
    frame["valid"] = valid
    volume = frame.volume.to_numpy(dtype=float, na_value=np.nan)
    frame["volume"] = np.where(valid & (volume >= 0) & np.isfinite(volume), volume, np.nan)
    frame["_source"] = frame["_source"].fillna("local_cache").astype(str) if "_source" in frame else "local_cache"
    return frame


@overload
def cached_history_reader(
    symbols: list[str], sessions: list[date], *, raw_sessions: list[date] | None = None,
    complete_closes: Literal[False] = False,
) -> Callable[[str], pd.DataFrame]: ...


@overload
def cached_history_reader(
    symbols: list[str], sessions: list[date], *, raw_sessions: list[date],
    complete_closes: Literal[True],
) -> Callable[[str], pd.DataFrame | np.ndarray]: ...


def cached_history_reader(
    symbols: list[str], sessions: list[date], *, raw_sessions: list[date] | None = None,
    complete_closes: bool = False,
) -> Callable[[str], pd.DataFrame | np.ndarray]:
    """全池/单股选择完整的单一来源，绝不把两种复权序列拼成一条。"""
    from kan.data.fetcher import cache_unavailable_reason, get_cached
    from kan.data.ohlc_history import PRICE_BASIS, CachedDailyHistory

    dates = raw_sessions if raw_sessions is not None else sessions
    panel = CachedDailyHistory(symbols, dates)

    # 观察只用对齐窗口内的收盘。所有日期、所有 OHLC 都有效才可省去逐股建表。
    closes: dict[str, np.ndarray] = {}
    if complete_closes and panel.values is not None and panel.loaded.all():
        prices = panel.values[..., :4]
        complete = _valid_prices(prices).all(axis=1)
        closes = {symbols[i]: prices[i, :, 3] for i in np.flatnonzero(complete)}

    def read(symbol: str) -> pd.DataFrame | np.ndarray:
        close = closes.get(symbol)
        daily = panel.get(symbol) if close is None else None
        has_daily = close is not None or daily is not None
        try:
            stock = (get_cached(symbol, at_basis=dates[-1].isoformat()) if has_daily else
                     get_cached(symbol))
        except (OSError, ValueError, TypeError) as exc:
            # ArrowInvalid 也属于 ValueError；解码文件失败与已解码后的业务校验分开呈现。
            if not has_daily:
                raise ValueError("本地行情文件无法读取，请重新获取该股票数据") from exc
            stock = None
        if close is not None:
            if stock is None or stock.empty:
                return close
            # 同基准逐股文件可能更长，沿用原有来源选择和逐值核对。
            daily = panel.get(symbol)
        if stock is not None and not stock.empty:
            if daily is None:
                return prepare_history(stock, sessions, through_cutoff=True).assign(amount=np.nan)
            # 同一截止复权基准下，保留完整且更长的逐股序列。较旧文件不能遮挡新截面。
            # 全局日期文件有缺口时，另一份完整序列也可单独使用，无需相互补行。
            if (stock.attrs.get("price_basis") == PRICE_BASIS
                and stock.attrs.get("price_basis_date") == dates[-1].isoformat()):
                try:
                    legacy = prepare_history(stock, sessions, through_cutoff=True)
                except (ValueError, TypeError):
                    # 辅助缓存的坏日期或重复行不能遮挡同日原始截面的证据。
                    legacy = None
                if (legacy is not None and not legacy.empty and legacy.index[0] <= dates[0]
                    and (not panel.loaded.all() or legacy.index[0] < dates[0])
                    and legacy.loc[dates[0]:, "valid"].all()):
                    overlap = pd.Index(dates)[panel.loaded]
                    prices = daily.set_index("date").reindex(overlap)[_PRICE_COLUMNS]
                    if np.allclose(legacy.loc[overlap, _PRICE_COLUMNS].to_numpy(), prices.to_numpy(),
                                   rtol=1e-12, atol=0, equal_nan=True):
                        legacy["amount"] = daily.set_index("date")["amount"]
                        return legacy
        if daily is not None:
            return prepare_history(daily, sessions, through_cutoff=True)
        if stock is None:
            raise CachedHistoryUnavailableError(cache_unavailable_reason(symbol))
        raise CachedHistoryUnavailableError("本地日线文件为空，请更新该股票数据")

    return read


def _market_metric_days(
    fields: list[tuple[StudyField, int | None]], sessions: list[date], points: list[date] | None,
) -> dict[date, set[str]]:
    """同一窗口只读一次，两个相距较远的对照日不扩展成整段历史。"""
    windows: dict[str, int] = {}
    for field, window in fields:
        if field in _MARKET_COLUMNS:
            column = _MARKET_COLUMNS[field]
            windows[column] = max(window or 1, windows.get(column, 0))
    if not windows:
        return {}
    if points is None:
        return {day: set(windows) for day in sessions}
    required: dict[date, set[str]] = {}
    for point in points:
        end = bisect_left(sessions, point) + 1
        if end > len(sessions) or sessions[end - 1] != point:
            raise ValueError(f"市值与换手率核对日期 {point} 不在本次交易日历中")
        for column, window in windows.items():
            for day in sessions[max(0, end - window):end]:
                required.setdefault(day, set()).add(column)
    return dict(sorted(required.items()))


def _daily_columns(day: date, columns: set[str], *, sync: bool = False) -> pd.DataFrame | None:
    """只读取本次条件所需来源，可用列不受其他来源缺失影响。"""
    from kan.data.metrics import exact_market_metrics

    daily = None
    if metrics := columns - _EVENT_COLUMNS:
        daily = exact_market_metrics(day, metrics, sync=sync)
    if events := columns & _EVENT_COLUMNS:
        from kan.data.market_events import exact_market_events

        records = exact_market_events(day, events, sync=sync)
        if records is not None:
            daily = records if daily is None else daily.merge(records, on="symbol", how="outer", validate="one_to_one")
    return daily


def sync_market_metrics(
    fields: list[tuple[StudyField, int | None]], sessions: list[date], points: list[date],
) -> None:
    """显式同步条件所需的同日截面，已有资料直接复用。"""

    for day, columns in _market_metric_days(fields, sessions, points).items():
        _daily_columns(day, columns, sync=True)


def with_market_metrics(
    read: Callable[[str], pd.DataFrame],
    fields: list[tuple[StudyField, int | None]],
    sessions: list[date],
    points: list[date] | None = None,
) -> Callable[[str], pd.DataFrame]:
    """以交易日和代码对齐本机指标，每日全市场截面只解码一次。"""
    required = _market_metric_days(fields, sessions, points)
    if not required:
        return read
    days = pd.Index(list(required))
    columns = sorted(set().union(*required.values()))
    # 按代码存连续数值，不保留每个交易日的完整截面和重复代码字符串。
    values: dict[str, np.ndarray] = {}
    for i, (day, wanted) in enumerate(required.items()):
        daily = _daily_columns(day, wanted)
        if daily is None:
            continue
        numeric = daily.reindex(columns=columns).apply(pd.to_numeric, errors="coerce")
        for code, row in zip(daily.symbol, numeric.to_numpy(dtype=float, na_value=np.nan), strict=True):
            if code not in values:
                values[code] = np.full((len(days), len(columns)), np.nan)
            values[code][i] = row

    def enriched(symbol: str) -> pd.DataFrame:
        frame = read(symbol).copy(deep=False)
        aligned = np.full((len(frame), len(columns)), np.nan)
        if symbol in values:
            positions = days.get_indexer(frame.index)
            found = positions >= 0
            aligned[found] = values[symbol][positions[found]]
        for i, column in enumerate(columns):
            frame[column] = aligned[:, i]
        return frame

    return enriched


def _previous_streak(close: pd.Series, paired: pd.Series, *, rising: bool) -> tuple[pd.Series, pd.Series]:
    """当前反向段紧接的前一段；段首未知时不能越过缺口猜测。"""
    up = close.gt(close.shift(1))
    down = close.lt(close.shift(1))
    current, current_exact = streak_counts(down if rising else up, paired)
    previous, previous_exact = streak_counts(up if rising else down, paired)
    values = np.full(len(close), np.nan)
    exact = np.ones(len(close), dtype=bool)
    current_values = current.to_numpy()
    no_segment = paired.to_numpy() & (current_values == 0)
    values[no_segment] = 0
    indices = np.flatnonzero(paired.to_numpy() & (current_values > 0) & current_exact.to_numpy())
    preceding = indices - current_values[indices].astype(int)
    values[indices] = previous.to_numpy()[preceding]
    exact[indices] = previous_exact.to_numpy()[preceding]
    return pd.Series(values, index=close.index), pd.Series(exact, index=close.index)


def calculate_metrics(frame: pd.DataFrame, fields: Iterable[MetricSpec], reference_prices: np.ndarray | None = None, *, swing_reversal_pct: float = 5, swing_points: list[date] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    close, valid = frame.close, frame.valid
    close_values, valid_values = close.to_numpy(dtype=float), valid.to_numpy(dtype=bool)
    paired = valid & valid.shift(1, fill_value=False)
    metrics: dict[str, Any] = {}
    exact: dict[str, Any] = {}
    metrics["change_pct"] = rolling_returns(close_values, valid_values, 1)
    swing_windows: dict[int, dict[str, np.ndarray]] = {}
    daily_metrics: dict[str, pd.Series] = {}
    averages: dict[int, pd.Series] = {}

    def average_close(length: int) -> pd.Series:
        if length not in averages:
            averages[length] = close.rolling(length).mean()
        return averages[length]

    for spec in fields:
        field, window = spec[0], spec[1]
        key = metric_key(spec)
        if key in exact:
            continue
        exact[key] = True
        if field == "change_pct":
            continue
        if field in STRUCTURE_FIELDS:
            metrics[key] = calculate_structure(frame, field, window, spec[2] if len(spec) == 3 else None)
            continue
        if field in _MARKET_COLUMNS:
            column = _MARKET_COLUMNS[field]
            if column not in daily_metrics:
                values = frame[column] if column in frame else pd.Series(np.nan, index=frame.index)
                usable = values.gt(0) if column == "total_mv" else values.ge(0)
                daily_metrics[column] = values.where(valid & usable & np.isfinite(values))
            series = daily_metrics[column]
            if field == "market_cap_yi":
                metrics[key] = series / 10_000
            elif field in {"turnover_rate", "free_turnover_rate"}:
                metrics[key] = series
            else:
                rolling = series.rolling(window)
                if field == "turnover_sum_pct" or column in _EVENT_COLUMNS:
                    metrics[key] = rolling.sum()
                elif field in {"turnover_max_pct", "free_turnover_max_pct"}:
                    metrics[key] = rolling.max()
                else:
                    metrics[key] = rolling.mean()
        elif field == "gap_pct":
            metrics[key] = change_pct(frame.open, close.shift(1))
        elif field == "body_pct":
            metrics[key] = change_pct(close, frame.open)
        elif field in _STREAKS:
            flags, known = {
                "up_days": (close.gt(close.shift(1)), paired),
                "down_days": (close.lt(close.shift(1)), paired),
                "bull_days": (close.gt(frame.open), valid),
                "bear_days": (close.lt(frame.open), valid),
                "joint_up_days": (close.gt(frame.open) & close.gt(close.shift(1)), paired),
            }[field]
            metrics[key], exact[key] = streak_counts(flags, known)
        elif field in _PREVIOUS_STREAKS:
            metrics[key], exact[key] = _previous_streak(close, paired, rising=field == "previous_up_days")
        elif window is not None:
            if field in _SWING_FIELDS:
                if window not in swing_windows:
                    results = {name: np.full(len(frame), np.nan) for name in _SWING_FIELDS}
                    complete = valid.rolling(window).sum().eq(window).to_numpy()
                    indices = np.flatnonzero(complete) if swing_points is None else np.array([frame.index.get_loc(day) for day in swing_points])
                    prices = close.to_numpy()
                    for index in indices:
                        if not complete[index]:
                            continue
                        scanned = scan_swings(prices[index - window + 1:index + 1], swing_reversal_pct)
                        results["swing_structure"][index] = scanned.structure if scanned.structure is not None else np.nan
                        results["swing_direction"][index] = scanned.direction
                        results["swing_count"][index] = scanned.count
                    swing_windows[window] = results
                metrics[key] = swing_windows[window][field]
            elif field in {"bull_count", "bear_count", "candle_balance"}:
                complete = valid.rolling(window).sum().eq(window)
                bulls = close.gt(frame.open).rolling(window).sum()
                bears = close.lt(frame.open).rolling(window).sum()
                metrics[key] = {"bull_count": bulls, "bear_count": bears, "candle_balance": bulls - bears}[field].where(complete)
            elif field in {"trend_slope", "trend_efficiency"}:
                complete = valid.rolling(window + 1).sum().eq(window + 1)
                if field == "trend_efficiency":
                    distance = close.diff().abs().rolling(window).sum()
                    metrics[key] = ((close - close.shift(window)).abs() / distance).where(distance.ne(0), 0).where(complete)
                else:
                    centered = np.arange(window + 1, dtype=float) - window / 2
                    variance = float(centered @ centered)
                    slope = np.full(len(close), np.nan)
                    if len(close) > window:
                        log_windows = np.lib.stride_tricks.sliding_window_view(np.log(close.to_numpy()), window + 1)
                        # 先减窗口首值，消除恒价基线与正负权重相消的尾差；不截断真实小斜率。
                        slope[window:] = ((log_windows - log_windows[:, :1]) @ centered) / variance
                    metrics[key] = pd.Series(np.expm1(slope) * 100, index=frame.index).where(complete)
            elif field in {"rising_days", "falling_days"}:
                complete = valid.rolling(window + 1).sum().eq(window + 1)
                flags = close.gt(close.shift(1)) if field == "rising_days" else close.lt(close.shift(1))
                metrics[key] = flags.rolling(window).sum().where(complete)
            elif field == "return_pct":
                metrics[key] = rolling_returns(close_values, valid_values, window)
            elif field == "min_segment_return_pct":
                metrics[key] = rolling_segment_returns(close_values, valid_values, window).min(axis=0)
            elif len(spec) == 3:
                secondary = spec[2]
                if field == "ma_spread_pct":
                    other = average_close(secondary)
                    metrics[key] = change_pct(average_close(window), other)
                elif field == "ma_change_pct":
                    base = average_close(window).shift(secondary)
                    metrics[key] = change_pct(average_close(window), base)
                elif field == "positive_segments":
                    metrics[key] = rolling_positive_segments(close_values, valid_values, window, secondary)
                elif field == "past_return_pct":
                    past = rolling_returns(close_values, valid_values, window)
                    metrics[key] = pd.Series(past, index=frame.index).shift(secondary).where(valid)
                elif field == "return_ex_top_pct":
                    metrics[key] = rolling_return_ex_top(close_values, window, secondary)
            elif field == "ma_close":
                metrics[key] = average_close(window)
            elif field == "ma_bias_pct":
                average = average_close(window)
                metrics[key] = change_pct(close, average)
            elif field == "return_ex_top2_pct":
                metrics[key] = rolling_return_ex_top(close_values, window, 2)
            elif field == "max_drawdown_pct":
                metrics[key] = rolling_max_drawdown(close_values, window)
            elif field == "volume_ratio":
                average = frame.volume.shift(1).rolling(window).mean()
                metrics[key] = (frame.volume / average).where(average.gt(0))
            elif field == "position":
                low = frame.low.rolling(window).min()
                span = frame.high.rolling(window).max() - low
                metrics[key] = ((close - low) / span * 100).where(span.gt(0))
            elif field == "low_age":
                metrics[key] = frame.low.rolling(window).apply(lambda values: float(np.argmin(values[::-1])), raw=True)
            elif field == "shape_distance":
                if reference_prices is None or len(reference_prices) < window:
                    raise ValueError("形态比较缺少完整参照窗口")
                reference = reference_prices[-window:]
                if not np.isfinite(reference).all() or (reference <= 0).any():
                    raise ValueError("形态参照包含缺失或无效价格")
                distances = np.full(len(close), np.nan)
                if len(close) >= window:
                    windows = np.lib.stride_tricks.sliding_window_view(close.to_numpy(), window)
                    normalized = windows / windows[:, :1] * 100
                    distances[window - 1:] = np.sqrt(np.mean((normalized - reference / reference[0] * 100) ** 2, axis=1))
                metrics[key] = distances
    return (
        pd.DataFrame(metrics, index=frame.index).replace([np.inf, -np.inf], np.nan),
        pd.DataFrame(exact, index=frame.index),
    )


def evaluate_values(
    condition: StudyCondition, values: np.ndarray, exact: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """历史与当日查询共用比较和下界规则。输入仅含需要判断的日期。"""
    matched = _OPS[condition.operator](values, condition.value)
    known = np.isfinite(values)
    if condition.operator in {"gte", "gt"}:
        known &= exact | matched
    elif condition.operator in {"lte", "lt"}:
        known &= exact | ~matched
    else:
        known &= exact | (values > condition.value)
    return matched & known, known


def evaluate_condition(condition: StudyCondition, metrics: pd.DataFrame, exact: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    key = condition.key
    hits, known = evaluate_values(
        condition, metrics[key].to_numpy(dtype=float, na_value=np.nan), exact[key].to_numpy(dtype=bool),
    )
    return pd.Series(hits, index=metrics.index), pd.Series(known, index=metrics.index)


def _evaluate(frame: pd.DataFrame, query: StudyQuery, reference_prices: np.ndarray | None = None) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    metrics, exact = calculate_metrics(frame, [condition.spec for condition in query.conditions], reference_prices, swing_reversal_pct=query.swing_reversal_pct)
    matched = pd.Series(True, index=frame.index)
    evaluated = pd.Series(True, index=frame.index)
    for condition in query.conditions:
        hits, known = evaluate_condition(condition, metrics, exact)
        matched &= hits
        evaluated &= known
    return metrics, exact, matched, evaluated


def swing_evidence(frame: pd.DataFrame, conditions: list[StudyCondition], reversal_pct: float) -> list[SwingEvidence]:
    """图证与指标共用转折识别；调用者先截断到待核对的截止日。"""
    result = []
    windows = sorted({item.window for item in conditions if item.field in _SWING_FIELDS and item.window is not None})
    for window in windows:
        evidence = SwingEvidence(window=window, reversal_pct=reversal_pct)
        sample = frame.tail(window)
        if len(sample) != window or not sample.valid.all():
            evidence.reason = f"最近 {window} 个市场交易日的完整行情不足，无法确认波段"
        else:
            prices = sample.close.to_numpy()
            scanned = scan_swings(prices, reversal_pct)
            evidence.structure, evidence.direction = scanned.structure, scanned.direction
            evidence.pivots = [SwingPivot(date=sample.index[pivot.index], price=pivot.price, kind=pivot.kind, confirmed_at=sample.index[pivot.confirmed_index]) for pivot in scanned.pivots]
            if scanned.structure in {-1, 1}:
                boundary_kind = "low" if scanned.structure == 1 else "high"
                boundary = next(pivot.price for pivot in reversed(scanned.pivots) if pivot.kind == boundary_kind)
                evidence.structure_broken = price_relation(float(prices[-1]), boundary) == -scanned.structure
            if scanned.structure is None:
                evidence.reason = "尚不足两组已确认波峰与波谷，无法判断结构"
            if scanned.direction:
                evidence.current = SwingLeg(
                    start_date=sample.index[scanned.start_index], start_price=float(prices[scanned.start_index]),
                    start_confirmed=bool(scanned.pivots),
                    extreme_date=sample.index[scanned.extreme_index], extreme_price=float(prices[scanned.extreme_index]),
                    direction="up" if scanned.direction == 1 else "down",
                    return_pct=float(prices[-1] / prices[scanned.start_index] - 1) * 100,
                    days=len(sample) - 1 - scanned.start_index,
                )
        result.append(evidence)
    return result


def _values(metrics: pd.DataFrame, exact: pd.DataFrame, index: int, query: StudyQuery) -> tuple[dict[str, float | None], list[str]]:
    keys = list(dict.fromkeys(item.key for item in query.conditions))
    return (
        {key: _number(metrics[key].iloc[index]) for key in keys},
        [key for key in keys if not exact[key].iloc[index]],
    )


def _selected_indices(hits: pd.Series, evaluated: pd.Series, start: int, query: StudyQuery, *, excluded_index: int | None = None) -> list[int]:
    candidates = [index for index in np.flatnonzero(hits.to_numpy()).tolist() if index != excluded_index]
    if query.sample_policy == "first":
        return [index for index in candidates if index >= start and index > 0 and evaluated.iloc[index - 1] and not hits.iloc[index - 1]]
    candidates = [index for index in candidates if index >= start]
    if query.sample_policy == "every":
        return candidates
    selected: list[int] = []
    for index in candidates:
        if not selected or index > selected[-1] + query.forward_days:
            selected.append(index)
    return selected


def _distribution(events: pd.DataFrame) -> StudyDistribution:
    values = events.loc[events.status.eq("complete"), "return_pct"] if not events.empty else pd.Series(dtype=float)
    if values.empty:
        return StudyDistribution()
    edges = [-np.inf, -10, -5, -2, 0, 2, 5, 10, np.inf]
    labels = ["低于 -10%", "-10% 至 -5%", "-5% 至 -2%", "-2% 至 0%", "0% 至 2%", "2% 至 5%", "5% 至 10%", "10% 及以上"]
    counts = pd.cut(values, edges, right=False, labels=labels).value_counts(sort=False)
    return StudyDistribution(
        count=len(values), positive=int(values.gt(0).sum()), negative=int(values.lt(0).sum()), flat=int(values.eq(0).sum()),
        positive_ratio_pct=float(values.gt(0).mean() * 100), mean_pct=float(values.mean()), median_pct=float(values.median()),
        p10_pct=float(values.quantile(.1)), p90_pct=float(values.quantile(.9)), min_pct=float(values.min()), max_pct=float(values.max()),
        bins=[StudyBin(label=label, count=int(counts[label])) for label in labels],
    )


def _event_records(frame: pd.DataFrame, indices: list[int], metrics: pd.DataFrame, exact: pd.DataFrame, query: StudyQuery, symbol: str, name: str, all_sessions: list[date], session_positions: dict[date, int]) -> list[dict]:
    records = []
    for index in indices:
        day = frame.index[index]
        end = index + query.forward_days
        target_index = session_positions[day] + query.forward_days
        target = all_sessions[target_index] if target_index < len(all_sessions) else None
        if end >= len(frame):
            status = "pending"
        elif not frame.valid.iloc[index + 1:end + 1].all():
            status = "missing"
        else:
            status = "complete"
        price = float(frame.close.iloc[index])
        values, lower_bounds = _values(metrics, exact, index, query)
        record = {
            "event_id": f"{symbol}-{day.isoformat()}", "symbol": symbol, "name": name,
            "event_date": day, "event_close": price, "forward_date": target, "status": status,
            "return_pct": float(frame.close.iloc[end] / price - 1) * 100 if status == "complete" else None,
            "max_return_pct": float(frame.high.iloc[index + 1:end + 1].max() / price - 1) * 100 if status == "complete" else None,
            "min_return_pct": float(frame.low.iloc[index + 1:end + 1].min() / price - 1) * 100 if status == "complete" else None,
            "values": values, "lower_bounds": lower_bounds,
        }
        records.append(record)
    return records


def _event_model(record: dict) -> StudyEvent:
    for key in ("return_pct", "max_return_pct", "min_return_pct"):
        record[key] = _number(record.get(key))
    if pd.isna(record.get("forward_date")):
        record["forward_date"] = None
    record["lower_bounds"] = list(record.get("lower_bounds", []))
    return StudyEvent.model_validate(record)


def reference_sessions(reference: StudyReference, conditions: list[StudyCondition], sessions: list[date], as_of: date) -> list[date]:
    if reference.as_of > as_of or reference.as_of not in sessions:
        raise ValueError("形态参照日必须是不晚于研究截止日的完整市场交易日")
    window = max(item.window or 0 for item in conditions if item.field == "shape_distance")
    end = sessions.index(reference.as_of) + 1
    if end < window:
        raise ValueError("参照股票缺少完整窗口，请先更新参照股票行情")
    return sessions[end - window:end]


def cached_reference_history(reference: StudyReference, conditions: list[StudyCondition], sessions: list[date], as_of: date) -> pd.DataFrame:
    dates = reference_sessions(reference, conditions, sessions, as_of)
    try:
        return cached_history_reader([reference.symbol], dates)(reference.symbol).reset_index()
    except CachedHistoryUnavailableError as exc:
        raise ValueError(f"参照股票缺少完整窗口：{exc}") from exc


def prepare_reference(reference: StudyReference, conditions: list[StudyCondition], sessions: list[date], as_of: date, history: pd.DataFrame | None) -> tuple[np.ndarray, list[StudyBar], str]:
    """当前筛选与历史研究共用同一参照窗口与完整性口径。"""
    dates = reference_sessions(reference, conditions, sessions, as_of)
    if history is None:
        raise ValueError("参照股票缺少完整窗口，请先更新参照股票行情")
    frame = prepare_history(history, dates)
    if not frame.valid.all():
        raise ValueError("参照股票窗口有行情缺口，请选择完整窗口或更新行情")
    source = " / ".join(dict.fromkeys(frame["_source"].astype(str)))
    bars = [StudyBar(date=day, **{column: _number(row[column]) for column in [*_PRICE_COLUMNS, "volume"]}) for day, row in frame.iterrows()]
    return frame.close.to_numpy(), bars, source


def _study_sessions(query: StudyQuery, complete_sessions: list[date]) -> list[date]:
    history_bars = max(condition.history_bars for condition in query.conditions)
    streak_history = [math.ceil(max(0, condition.value)) + 2 for condition in query.conditions if condition.field in _STREAKS]
    # 连续条件按阈值取得足以判定的前置记录；超过已知段时仍保留 lower_bound。
    warmup = max(31, history_bars, *streak_history)
    return complete_sessions[-(query.lookback_days + warmup):]


def evaluate_study(query: StudyQuery, histories: Iterable[tuple[str, str, pd.DataFrame | None]], sessions: list[date], as_of: date, *, study_id: str = "study", run_id: str = "run", reference_history: pd.DataFrame | None = None, _prepared: bool = False) -> tuple[StudyResult, pd.DataFrame, pd.DataFrame]:
    """无取数、无写入的研究计算；历史条件只读取当日及之前的数据。"""
    complete_sessions = [day for day in sessions if day <= as_of]
    session_positions = {day: index for index, day in enumerate(sessions)}
    if not complete_sessions or complete_sessions[-1] != as_of:
        raise ValueError("交易日历不包含研究截止日")
    calendar = _study_sessions(query, complete_sessions)
    start = max(0, len(calendar) - query.lookback_days)
    coverage = StudyCoverage(calendar_days=len(calendar) - start)
    matches: list[StudyMatch] = []
    events: list[dict] = []
    frozen: list[pd.DataFrame] = []
    unavailable: list[str] = []
    warnings = [
        "股票池是本次选择的成员，用它研究历史不等于历史时点全市场；已退市或未在当前池内的股票不在样本中。",
        "使用本地缓存的日线复权序列；结果是历史报价分布，不是成交收益或未来概率。",
    ]
    reference_prices = None
    reference_bars: list[StudyBar] = []
    reference_source = None
    if query.reference is not None:
        reference_prices, reference_bars, reference_source = prepare_reference(query.reference, query.conditions, sessions, as_of, reference_history)
        warnings.append("这是事后形态检索：参照形态可能包含历史事件当时尚未知的信息，不能解释为可事前执行的策略回测；同股票同参照日期的自匹配已排除。")
    for symbol, name, raw in histories:
        coverage.total_symbols += 1
        if raw is None or raw.empty:
            coverage.missing_symbols += 1
            unavailable.append(symbol)
            continue
        symbol_calendar = calendar
        if any(condition.field in _PREVIOUS_STREAKS for condition in query.conditions):
            first_cached = raw.index[0] if _prepared else pd.to_datetime(raw["date"]).min().date()
            symbol_calendar = [day for day in complete_sessions if day >= min(calendar[0], first_cached)]
        symbol_start = symbol_calendar.index(calendar[start])
        if _prepared:
            # 共享 reader 已按复权口径验证 OHLC。为研究范围补齐上市前空行以保留完整分母。
            frame = raw.reindex(symbol_calendar)
            frame["valid"] = frame.valid.eq(True)
        else:
            frame = prepare_history(raw, symbol_calendar)
        coverage.cached_symbols += 1
        metrics, exact, hits, evaluated = _evaluate(frame, query, reference_prices)
        coverage.valid_stock_days += int(frame.valid.iloc[symbol_start:].sum())
        coverage.evaluated_stock_days += int(evaluated.iloc[symbol_start:].sum())
        self_index = symbol_calendar.index(query.reference.as_of) if query.reference is not None and query.reference.symbol == symbol and query.reference.as_of in symbol_calendar else None
        self_hit = self_index is not None and self_index >= symbol_start and bool(hits.iloc[self_index])
        coverage.self_matches_excluded += int(self_hit)
        coverage.matched_stock_days += int(hits.iloc[symbol_start:].sum()) - int(self_hit)
        coverage.current_evaluated += int(evaluated.iloc[-1])
        if not evaluated.iloc[-1]:
            unavailable.append(symbol)
        if hits.iloc[-1] and self_index != len(frame) - 1:
            values, bounds = _values(metrics, exact, len(frame) - 1, query)
            matches.append(StudyMatch(symbol=symbol, name=name, date=as_of, close=float(frame.close.iloc[-1]), change_pct=_number(metrics.change_pct.iloc[-1]), values=values, lower_bounds=bounds))
        indices = _selected_indices(hits, evaluated, symbol_start, query, excluded_index=self_index)
        events.extend(_event_records(frame, indices, metrics, exact, query, symbol, name, sessions, session_positions))
        if indices or hits.iloc[-1]:
            saved = frame.reset_index(names="date")
            saved["symbol"], saved["name"] = symbol, name
            # 封存当次条件使用的同日原值，复核不读取后来更新的行情截面。
            extras = sorted((_MARKET_SOURCES | {"amount"}).intersection(saved.columns))
            frozen.append(saved[["symbol", "name", "date", *_PRICE_COLUMNS, "volume", "_source", *extras]])
    coverage.historical_stock_days = coverage.total_symbols * coverage.calendar_days
    coverage.current_matches = len(matches)
    coverage.current_missing = coverage.total_symbols - coverage.current_evaluated
    event_frame = pd.DataFrame(events)
    if not event_frame.empty:
        event_frame = event_frame.sort_values(["event_date", "symbol"], ascending=[False, True]).reset_index(drop=True)
        counts = event_frame.status.value_counts()
        coverage.complete_events = int(counts.get("complete", 0))
        coverage.pending_events = int(counts.get("pending", 0))
        coverage.missing_events = int(counts.get("missing", 0))
    coverage.selected_events = len(events)
    if coverage.current_missing:
        warnings.append(f"截至 {as_of}，{coverage.current_missing} 只股票缺少完整条件所需行情；未把它们当作不符合。")
    if query.sample_policy == "first":
        warnings.append("首次满足只在上一交易日可评估且不满足时计入；数据边界不冒充新事件。")
    if query.sample_policy == "every":
        warnings.append("逐日样本可能重叠，同一行情过程不能当作独立重复实验。")
    result = StudyResult(
        study_id=study_id, run_id=run_id, query=query, created_at=datetime.now(UTC), as_of=as_of,
        start_date=calendar[start], universe_note="当前选择的股票池历史；非历史时点全市场",
        coverage=coverage, distribution=_distribution(event_frame), current_matches=sorted(matches, key=lambda item: item.symbol),
        events=[_event_model(item) for item in event_frame.head(50).to_dict("records")],
        events_total=len(events), unavailable_symbols=unavailable, reference_bars=reference_bars, reference_source=reference_source, warnings=warnings,
    )
    return result, event_frame, pd.concat(frozen, ignore_index=True) if frozen else pd.DataFrame()


def _run_dir(run_id: str) -> Path:
    if not run_id or any(character not in "0123456789abcdef" for character in run_id) or len(run_id) != 32:
        raise ValueError("研究运行 ID 无效")
    return paths.BASE_DIR / "market_studies" / run_id


def _load_run(run_id: str) -> StudyResult:
    _run_dir(run_id)
    payload = workspace_db.get_state(f"{_RUN}{run_id}")
    if payload is None:
        raise ValueError("这份研究结果不存在")
    return StudyResult.model_validate(payload)


def run_study(query: StudyQuery, *, study_id: str | None = None) -> StudyResult:
    sessions, as_of = resolve_market_calendar(query.as_of)
    members = resolve_study_members(query.universe, query.codes)
    if not members:
        raise ValueError("当前研究股票池为空，请填写明确代码或先添加个人研究对象")
    old_payload = workspace_db.get_state(f"{_STUDY}{study_id}") if study_id else None
    if study_id is not None and old_payload is None:
        raise ValueError("研究不存在")
    previous = _load_run(str(old_payload["last_run_id"])) if old_payload else None
    if previous is not None and previous.query.model_dump(exclude={"as_of"}) != query.model_dump(exclude={"as_of"}):
        raise ValueError("修改条件请创建一份新研究，同条件重跑不会改写原研究问题")
    actual_study_id, run_id = study_id or uuid4().hex, uuid4().hex
    reference_history = None
    if query.reference:
        if previous is not None:
            reference_history = pd.DataFrame([bar.model_dump() for bar in previous.reference_bars])
            reference_history["_source"] = previous.reference_source or "local_cache"
        else:
            reference_history = cached_reference_history(query.reference, query.conditions, sessions, as_of)
    complete = [day for day in sessions if day <= as_of]
    reader = cached_history_reader([symbol for symbol, _ in members], complete, raw_sessions=_study_sessions(query, complete))
    # “首次满足”还需要研究起点的上一交易日，否则无法判断是否首次进入。
    count = query.lookback_days + int(query.sample_policy == "first")
    reader = with_market_metrics(
        reader, [(item.field, item.window) for item in query.conditions], complete, complete[-count:],
    )

    def histories() -> Iterable[tuple[str, str, pd.DataFrame | None]]:
        for symbol, name in members:
            try:
                frame = reader(symbol)
            except CachedHistoryUnavailableError:
                frame = None
            yield symbol, name, frame

    result, events, bars = evaluate_study(query, histories(), sessions, as_of, study_id=actual_study_id,
                                          run_id=run_id, reference_history=reference_history, _prepared=True)
    if previous:
        old = {item.symbol for item in previous.current_matches}
        new = {item.symbol for item in result.current_matches}
        outside_scope = old - {symbol for symbol, _name in members}
        unknown = set(result.unavailable_symbols) | outside_scope
        result.diff = StudyDiff(previous_run_id=previous.run_id, previous_as_of=previous.as_of, added=sorted(new - old), removed=sorted(old - new - unknown), unavailable=sorted((old - new) & unknown))
        if outside_scope:
            result.warnings.append(f"旧匹配对象 {', '.join(sorted(outside_scope))} 已不在本次股票池，列为无法核对，未判作条件不满足。")
    directory = _run_dir(run_id)
    directory.mkdir(parents=True, mode=0o700)
    if not events.empty:
        events.to_parquet(directory / "events.parquet", index=False)
    if not bars.empty:
        bars.to_parquet(directory / "bars.parquet", index=False)
    summary = StudySummary(
        study_id=actual_study_id, title=query.title, query=query,
        created_at=datetime.fromisoformat(str(old_payload["created_at"])) if old_payload else result.created_at,
        last_run_at=result.created_at, last_run_id=run_id, as_of=as_of,
        current_count=len(result.current_matches), event_count=result.events_total,
    )
    with workspace_db.transaction() as conn:
        index = workspace_db.get_state(_INDEX, conn=conn) or {"ids": []}
        ids = cast(list[str], index["ids"])
        workspace_db.put_state(_RUN + run_id, result.model_dump(mode="json"), conn=conn)
        workspace_db.put_state(_STUDY + actual_study_id, summary.model_dump(mode="json"), conn=conn)
        workspace_db.put_state(_INDEX, {"ids": [actual_study_id, *(item for item in ids if item != actual_study_id)]}, conn=conn)
    return result


def list_studies() -> list[StudySummary]:
    index = workspace_db.get_state(_INDEX) or {"ids": []}
    return [StudySummary.model_validate(workspace_db.get_state(_STUDY + item)) for item in cast(list[str], index["ids"])]


def get_study(study_id: str) -> StudyResult:
    payload = workspace_db.get_state(_STUDY + study_id)
    if payload is None:
        raise ValueError("研究不存在")
    return _load_run(str(payload["last_run_id"]))


def rerun_study(study_id: str, *, latest: bool = False) -> StudyResult:
    previous = get_study(study_id)
    query = previous.query.model_copy(update={"as_of": None if latest else previous.as_of})
    return run_study(query, study_id=study_id)


def study_events(run_id: str, *, offset: int = 0, limit: int = 50) -> StudyEventPage:
    import pyarrow.parquet as pq

    run = _load_run(run_id)
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("事件分页需要 offset >= 0、1 <= limit <= 200")
    items: list[StudyEvent] = []
    path = _run_dir(run_id) / "events.parquet"
    if path.exists():
        seen = 0
        for batch in pq.ParquetFile(path).iter_batches(batch_size=1_024):
            if seen + len(batch) > offset:
                start = max(0, offset - seen)
                records = batch.slice(start, min(limit - len(items), len(batch) - start)).to_pylist()
                items.extend(_event_model(item) for item in records)
            seen += len(batch)
            if len(items) >= limit:
                break
    return StudyEventPage(run_id=run_id, total=run.events_total, offset=offset, limit=limit, items=items)


def study_evidence(run_id: str, symbol: str, event_date: date) -> StudyEvidence:
    run = _load_run(run_id)
    if run.query.reference and run.query.reference.symbol == symbol and run.query.reference.as_of == event_date:
        raise ValueError("参照股票自身的同日窗口已排除，不属于匹配结果")
    path = _run_dir(run_id) / "bars.parquet"
    if not path.exists():
        raise ValueError("该结果没有可查看的行情证据")
    raw = pd.read_parquet(path, filters=[("symbol", "=", symbol)])
    if raw.empty:
        raise ValueError("该股票不在本次结果的图证中")
    sessions = [pd.Timestamp(item).date() for item in raw.date]
    if event_date not in sessions:
        raise ValueError("该日期不在本次研究图证中")
    frame = prepare_history(raw, sessions)
    reference_prices = np.array([bar.close for bar in run.reference_bars], dtype=float) if run.reference_bars else None
    metrics, exact, hits, _evaluated = _evaluate(frame, run.query, reference_prices)
    index = sessions.index(event_date)
    if not hits.iloc[index]:
        raise ValueError("该股票在指定日期未满足本次研究条件")
    checks = []
    for condition in run.query.conditions:
        matched, known = evaluate_condition(condition, metrics, exact)
        checks.append(StudyCheck(condition=condition, actual=_number(metrics[condition.key].iloc[index]), bound="exact" if exact[condition.key].iloc[index] else "at_least", matched=bool(matched.iloc[index]) if known.iloc[index] else None))
    events_path = _run_dir(run_id) / "events.parquet"
    outcome = None
    if events_path.exists():
        found = pd.read_parquet(events_path, filters=[("symbol", "=", symbol), ("event_date", "=", event_date)])
        if not found.empty:
            outcome = _event_model(found.iloc[0].to_dict())
    before = max(30, max(item.history_bars for item in run.query.conditions))
    if any(item.field in _PREVIOUS_STREAKS for item in run.query.conditions):
        before = index  # 前后两段须可逐日核对，不能只显示固定 30 日尾部。
    else:
        counts = [metrics[item.key].iloc[index] for item in run.query.conditions if item.field in _STREAKS]
        before = max(before, *(int(value) + 1 for value in counts if pd.notna(value))) if counts else before
    shown = frame.iloc[max(0, index - before):index + run.query.forward_days + 1]
    source = " / ".join(dict.fromkeys(shown.loc[shown.valid, "_source"].astype(str)))
    return StudyEvidence(
        run_id=run_id, symbol=symbol, name=str(raw.name.iloc[0]), event_date=event_date, source=source,
        bars=[StudyBar(date=day, **{column: _number(row[column]) for column in [*_PRICE_COLUMNS, "volume"]}) for day, row in shown.iterrows()],
        reference_bars=run.reference_bars, reference_source=run.reference_source,
        conditions=checks, outcome=outcome,
        swings=swing_evidence(frame.iloc[:index + 1], run.query.conditions, run.query.swing_reversal_pct),
        warnings=["图中空缺表示当次保存的数据缺口；所有价格为当次缓存复权口径。"],
    )
