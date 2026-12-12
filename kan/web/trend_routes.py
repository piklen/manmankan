"""趋势发现薄 HTTP 适配器。"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from kan.domain.market_study import StudyModel
from kan.infra.log import redact_text
from kan.service.trend_search import (
    ListingBoard,
    SavedTrendSearch,
    SaveTrendSearchRequest,
    TrendSearchEvidence,
    TrendSearchEvidenceRequest,
    TrendSearchQuery,
    TrendSearchResult,
    delete_saved_trend,
    list_saved_trends,
    save_trend_search,
    search_trends,
    sync_trend_history,
    trend_search_evidence,
)
from kan.service.trend_summary import TrendSummary, recheck_query
from kan.web.api_models import DeleteResponse

router = APIRouter(prefix="/api/v1/trends", tags=["trends"])


class TrendSyncResult(StudyModel):
    as_of: date
    sessions: int
    fetched: int
    existing: int


@router.post("/recheck", response_model=TrendSearchQuery)
def recheck_trends(previous: TrendSummary | TrendSearchResult) -> TrendSearchQuery:
    """校验下载的结果，返回可编辑的名单，不读取行情或自动运行。"""
    try:
        return recheck_query(previous)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_result", "message": str(exc)}) from exc


@router.post("/sync", response_model=TrendSyncResult)
def sync_trends(query: TrendSearchQuery) -> TrendSyncResult:
    """用户主动请求时，按两日条件和展示列补齐本机资料。"""
    try:
        return TrendSyncResult.model_validate(sync_trend_history(query))
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=422, detail={"code": "sync_failed", "message": redact_text(str(exc))}) from exc


@router.post("/search", response_model=TrendSearchResult)
def trend_search(query: TrendSearchQuery) -> TrendSearchResult:
    try:
        return search_trends(query)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_query", "message": str(exc)}) from exc


@router.get("/search", response_model=TrendSearchResult)
def browse_trends(
    universe: Literal["all", "personal", "codes"] = "all",
    codes: Annotated[list[str] | None, Query()] = None,
    industries: Annotated[list[str] | None, Query()] = None,
    boards: Annotated[list[ListingBoard] | None, Query()] = None,
    as_of: date | None = None,
    exclude_st: bool = False,
    compare_to: Literal["previous_session"] | date | None = None,
) -> TrendSearchResult:
    try:
        return search_trends(TrendSearchQuery(universe=universe, codes=codes or [], industries=industries or [], boards=boards or [], as_of=as_of, compare_to=compare_to, exclude_st=exclude_st))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_query", "message": str(exc)}) from exc


@router.post("/search/evidence", response_model=TrendSearchEvidence)
def search_evidence(request: TrendSearchEvidenceRequest) -> TrendSearchEvidence:
    try:
        return trend_search_evidence(request.query, request.symbol, request.at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "data_unavailable", "message": str(exc)}) from exc


@router.get("/saved", response_model=list[SavedTrendSearch])
def saved_trends() -> list[SavedTrendSearch]:
    return list_saved_trends()


@router.post("/saved", response_model=SavedTrendSearch, status_code=201)
def save_trend(request: SaveTrendSearchRequest) -> SavedTrendSearch:
    return save_trend_search(request.title, request.query)


@router.delete("/saved/{saved_id}", response_model=DeleteResponse)
def delete_trend(saved_id: str) -> DeleteResponse:
    return DeleteResponse(deleted=delete_saved_trend(saved_id))
