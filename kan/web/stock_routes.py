"""本机股票名称查找与默认自选组，和 CLI 共享读写事务。"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from sqlite3 import DatabaseError
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StringConstraints

from kan.core.models import Stock
from kan.data.industry_map import load_cached_sw_l1_map
from kan.domain.workspace import StrictModel
from kan.storage import watchlist
from kan.storage.watchlist_names import load_local_stock_names, looks_like_a_share_code

router = APIRouter(prefix="/api/v1", tags=["stocks"])
StockCode = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class StockMatch(StrictModel):
    symbol: str
    name: str
    industry: str | None


class WatchlistItem(StockMatch):
    added_at: date


class WatchlistAddRequest(StrictModel):
    symbol: StockCode = Field(description="六位股票代码")


def _compact(value: str) -> str:
    return "".join(value.split()).casefold()


@router.get("/stocks/search")
def search_stocks(q: Annotated[str, Query(min_length=1, max_length=80)]) -> list[StockMatch]:
    """只查本机已有名称与行业；输入不会发送给行情提供方。"""
    term = _compact(q)
    if not term:
        return []
    matches = []
    for symbol, name in load_local_stock_names().items():
        label = _compact(name)
        if term in symbol or term in label:
            exact = term in (symbol, label)
            prefix = symbol.startswith(term) or label.startswith(term)
            matches.append((not exact, not prefix, symbol, name))
    industries = load_cached_sw_l1_map()
    return [
        StockMatch(symbol=code, name=name, industry=industries.get(code))
        for _, _, code, name in sorted(matches)[:12]
    ]


@contextmanager
def _watchlist_access() -> Iterator[None]:
    try:
        yield
    except watchlist.WatchlistConflictError as exc:
        raise HTTPException(
            409, detail={"code": "watchlist_changed", "message": "自选已变更，请刷新后重试。"}
        ) from exc
    except watchlist.WatchlistCorruptError as exc:
        raise HTTPException(
            409,
            detail={
                "code": "watchlist_corrupt",
                "message": "本机自选数据损坏，请检查原文件或备份。",
            },
        ) from exc
    except (OSError, DatabaseError) as exc:
        raise HTTPException(
            503,
            detail={
                "code": "watchlist_unavailable",
                "message": "无法访问本机自选，请检查存储与权限。",
            },
        ) from exc


@router.get("/watchlist")
def list_watchlist() -> list[WatchlistItem]:
    with _watchlist_access():
        stocks = watchlist.list_all()
    industries = load_cached_sw_l1_map()
    return [
        WatchlistItem(
            symbol=stock.symbol,
            name=stock.name,
            added_at=stock.added_at,
            industry=industries.get(stock.symbol),
        )
        for stock in stocks
    ]


@router.post("/watchlist")
def add_watchlist(payload: WatchlistAddRequest) -> list[WatchlistItem]:
    with _watchlist_access():
        symbol = payload.symbol
        name = load_local_stock_names().get(symbol)
        if not name and not looks_like_a_share_code(symbol):
            raise HTTPException(
                422,
                detail={"code": "invalid_symbol", "message": "未识别的 A 股代码，请核对后再试。"},
            )
        watchlist.add_many([Stock(symbol=symbol, name=name or symbol, added_at=date.today())])
    return list_watchlist()


@router.delete("/watchlist/{symbol}")
def remove_watchlist(symbol: StockCode) -> list[WatchlistItem]:
    with _watchlist_access():
        watchlist.remove_many({symbol})
    return list_watchlist()
