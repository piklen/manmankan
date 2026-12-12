"""趋势地图、研究实验和本机数据管理实际使用的 HTTP 入口。"""
from __future__ import annotations

import json
from datetime import date
from typing import Annotated, Any, NoReturn

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from kan import __version__
from kan.domain.discovery import DiscoveryQuery
from kan.domain.focus import FocusAddRequest, FocusSnapshot
from kan.domain.job import MarketRefreshRequest, MarketRefreshScope, WorkspaceJob
from kan.domain.market_study import (
    StudyEventPage,
    StudyEvidence,
    StudyModel,
    StudyQuery,
    StudyRefreshRequest,
    StudyResult,
    StudySummary,
)
from kan.domain.workspace import Candidate, CandidateList
from kan.service import focus_service, follow, job_service, market_study, programs
from kan.service.experiments import ExperimentRequest, ExperimentResult, run_experiment
from kan.service.hold_service import build_hold_summary
from kan.service.local_programs import LocalProgram, local_program, local_programs
from kan.service.replay import read_result
from kan.service.trend_audit import TrendProgramRequest
from kan.storage import positions, watchlist, workspace_db
from kan.web.api_models import (
    ApiMeta,
    CandidateUpsertRequest,
    CashUpdateRequest,
    DeleteResponse,
    DiscoveryDataPlan,
    HealthResponse,
    PortfolioResponse,
    PositionCreateRequest,
    SettingsFactsResponse,
    SettingsUpdateRequest,
)
from kan.web.serialize import serialize_hold

router = APIRouter(prefix="/api/v1", tags=["v1"])


def _value_error(exc: ValueError) -> NoReturn:
    raise HTTPException(
        status_code=400,
        detail={"code": "invalid_request", "message": str(exc), "hint": None},
    ) from exc


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse()


@router.get("/meta", response_model=ApiMeta)
def meta() -> ApiMeta:
    return ApiMeta(
        product_version=__version__,
        capabilities=[
            "market-discovery", "observations", "trend-search", "pattern-search", "market-studies", "frozen-evidence",
            "personal-universe", "experiments", "research-programs", "follow", "stock-search", "watchlist", "typed-openapi",
        ],
    )


@router.get("/programs/examples")
def program_examples() -> list[programs.ProgramExample]:
    return programs.program_examples()


@router.post("/programs/from-trend")
def convert_trend(payload: TrendProgramRequest) -> programs.ResearchProgram:
    try:
        return payload.to_program()
    except ValueError as exc:
        _value_error(exc)


@router.get("/programs/local")
def list_local_programs() -> list[LocalProgram]:
    return local_programs()


@router.get("/programs/local/{record_id}")
def get_local_program(record_id: str) -> programs.ProgramResult:
    try:
        return local_program(record_id)
    except ValueError as exc:
        _value_error(exc)


@router.post("/programs/replay")
def replay_program(payload: dict[str, Any]) -> programs.ProgramResult:
    try:
        return read_result(payload)
    except ValueError as exc:
        _value_error(exc)


@router.post("/programs/validate")
def validate_program(payload: programs.ResearchProgram) -> programs.ResearchProgram:
    return payload


@router.post("/programs/freeze")
def freeze_program_scope(payload: programs.ResearchProgram) -> programs.ResearchProgram:
    try:
        return programs.freeze_program_scope(payload)
    except ValueError as exc:
        _value_error(exc)


@router.post("/programs/plan")
def plan_program(payload: programs.ResearchProgram) -> programs.ProgramPlan:
    try:
        return programs.plan_program(payload)
    except ValueError as exc:
        _value_error(exc)


class SavedSource(StudyModel):
    result: dict[str, Any]
    group: str | None = None
    from_day: date | None = None
    from_change: follow.DayChange | None = None


class MatchedSource(StudyModel):
    event_date: date
    codes: list[str]


class FollowPayload(StudyModel):
    request: follow.FollowRequest
    sync: bool = False


@router.post("/programs/source")
def program_source(payload: SavedSource) -> MatchedSource:
    """导入只解析选定的事件日和名单，不执行文件中的条件或请求外部数据。"""
    try:
        raw = json.dumps(payload.result, allow_nan=False).encode()
        day, codes = follow.source_matches(
            raw, group=payload.group, from_day=payload.from_day, from_change=payload.from_change,
        )
        return MatchedSource(event_date=day, codes=codes)
    except ValueError as exc:
        _value_error(exc)


@router.post("/programs/follow")
def follow_matches(payload: FollowPayload) -> follow.FollowResult:
    try:
        return follow.run_follow(payload.request, sync=payload.sync)
    except (RuntimeError, OSError, ValueError) as exc:
        _program_error(exc)


def _program_error(exc: Exception) -> NoReturn:
    from kan.infra.log import redact_text

    raise HTTPException(status_code=400, detail={
        "code": "program_failed", "message": redact_text(str(exc)), "hint": None,
    }) from exc


@router.post("/programs/run")
def run_program(payload: programs.ProgramRequest) -> programs.ProgramResult:
    try:
        return programs.run_program(payload.program, sync=payload.sync)
    except (RuntimeError, OSError, ValueError) as exc:
        _program_error(exc)


@router.get("/experiments/prefill")
def experiment_prefill(request: Request) -> ExperimentRequest | None:
    """仅返回启动本次 Web 时显式传入的组条件，不写入存档。"""
    return request.app.state.experiment


@router.post("/experiments/validate")
def validate_experiment(payload: ExperimentRequest) -> ExperimentRequest:
    """仅校验并规范化导入的条件，不读取行情或保存研究。"""
    return payload


@router.post("/experiments")
def experiment(payload: ExperimentRequest) -> ExperimentResult:
    try:
        return run_experiment(payload)
    except ValueError as exc:
        _value_error(exc)


@router.get("/studies/catalog", response_model=list[dict[str, object]])
def study_catalog() -> list[dict[str, object]]:
    return market_study.FIELD_CATALOG


@router.get("/studies", response_model=list[StudySummary])
def studies() -> list[StudySummary]:
    return market_study.list_studies()


@router.post("/studies/run", response_model=StudyResult, status_code=201)
def run_study(payload: StudyQuery) -> StudyResult:
    try:
        return market_study.run_study(payload)
    except ValueError as exc:
        _value_error(exc)


@router.post("/studies/refresh", response_model=WorkspaceJob, status_code=202)
def refresh_study_data(payload: StudyRefreshRequest) -> WorkspaceJob:
    scopes = {"all": MarketRefreshScope.ALL, "personal": MarketRefreshScope.FOCUS, "codes": MarketRefreshScope.CODES,
              "missing_sessions": MarketRefreshScope.MISSING_SESSIONS}
    try:
        return job_service.start_market_refresh_job(MarketRefreshRequest(
            scope=scopes[payload.universe], codes=payload.codes, days=payload.days, as_of=payload.as_of,
        ))
    except ValueError as exc:
        _value_error(exc)


@router.post("/discovery/data-plan", response_model=DiscoveryDataPlan)
def discovery_data_plan(payload: DiscoveryQuery) -> DiscoveryDataPlan:
    from kan.core.trading_calendar import clear_memo
    from kan.service.job_service import plan_discovery_data

    try:
        # 用户重新准备数据时允许首取失败的日历恢复；有效磁盘缓存仍会复用。
        clear_memo()
        return DiscoveryDataPlan(**plan_discovery_data(payload))
    except ValueError as exc:
        _value_error(exc)


@router.get("/studies/runs/{run_id}/events", response_model=StudyEventPage)
def study_events(run_id: str, offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> StudyEventPage:
    try:
        return market_study.study_events(run_id, offset=offset, limit=limit)
    except ValueError as exc:
        _value_error(exc)


@router.get("/studies/runs/{run_id}/evidence", response_model=StudyEvidence)
def study_evidence(run_id: str, symbol: str, date: date) -> StudyEvidence:
    try:
        return market_study.study_evidence(run_id, symbol, date)
    except ValueError as exc:
        _value_error(exc)


@router.get("/studies/{study_id}", response_model=StudyResult)
def study(study_id: str) -> StudyResult:
    try:
        return market_study.get_study(study_id)
    except ValueError as exc:
        _value_error(exc)


@router.post("/studies/{study_id}/rerun", response_model=StudyResult, status_code=201)
def rerun_study(study_id: str, latest: bool = False) -> StudyResult:
    try:
        return market_study.rerun_study(study_id, latest=latest)
    except ValueError as exc:
        _value_error(exc)


@router.get("/focus", response_model=FocusSnapshot)
def focus() -> FocusSnapshot:
    return focus_service.build_focus_snapshot()


@router.post("/focus", response_model=Candidate, status_code=201)
def add_focus(payload: FocusAddRequest) -> Candidate:
    try:
        return focus_service.add_focus(payload.symbol)
    except ValueError as exc:
        _value_error(exc)


def _portfolio_response() -> PortfolioResponse:
    payload = serialize_hold(build_hold_summary())
    return PortfolioResponse.model_validate(payload)


@router.get("/portfolio", response_model=PortfolioResponse)
def portfolio() -> PortfolioResponse:
    return _portfolio_response()


@router.put("/portfolio/cash", response_model=PortfolioResponse)
def update_portfolio_cash(payload: CashUpdateRequest) -> PortfolioResponse:
    try:
        positions.set_cash(payload.cash)
    except ValueError as exc:
        _value_error(exc)
    return _portfolio_response()


@router.post("/portfolio/positions", response_model=PortfolioResponse)
def create_portfolio_position(payload: PositionCreateRequest) -> PortfolioResponse:
    try:
        positions.add_position(
            payload.code,
            cost=payload.cost,
            shares=payload.shares,
            name=payload.name,
            merge=payload.merge,
        )
    except ValueError as exc:
        _value_error(exc)
    return _portfolio_response()


@router.delete("/portfolio/positions/{symbol}", response_model=PortfolioResponse)
def delete_portfolio_position(symbol: str) -> PortfolioResponse:
    try:
        positions.remove_position(symbol)
    except ValueError as exc:
        _value_error(exc)
    return _portfolio_response()


@router.get("/settings", response_model=SettingsFactsResponse)
def settings() -> SettingsFactsResponse:
    from kan.web.workspace_views import _token_status, settings_facts

    try:
        facts = settings_facts()
        token = _token_status()
    except ValueError as exc:
        _value_error(exc)
    return SettingsFactsResponse(
        data_dir=str(facts["data_dir"]),
        workspace_db=str(workspace_db.database_path()),
        kline_cache_files=int(facts["kline_cache_files"]),
        tushare_endpoint_domain=str(facts["tushare_endpoint_domain"]),
        tushare_configured=bool(token["configured"]),
        tushare_masked=str(token["masked"]) if token["masked"] is not None else None,
        tushare_token_source=token["source"],
        tushare_endpoint_source=facts["tushare_endpoint_source"],
        state_backend="sqlite" if workspace_db.state_backend_enabled() else "legacy",
    )


@router.put("/settings", response_model=SettingsFactsResponse)
def update_settings(payload: SettingsUpdateRequest) -> SettingsFactsResponse:
    from kan.web.workspace_views import update_data_connection

    try:
        update_data_connection(payload.token.get_secret_value() if payload.token else None, payload.endpoint)
    except ValueError as exc:
        _value_error(exc)
    return settings()


@router.get("/candidate-lists", response_model=list[CandidateList])
def candidate_lists() -> list[CandidateList]:
    return workspace_db.list_candidate_lists()


@router.put(
    "/candidate-lists/{list_id}/candidates/{symbol}",
    response_model=Candidate,
)
def upsert_candidate(
    list_id: str,
    symbol: str,
    payload: Annotated[CandidateUpsertRequest, Body()],
) -> Candidate:
    try:
        normalized = watchlist._normalize_symbol(symbol)
        names = watchlist.load_stock_names_cache(allow_stale=True) or {}
        name = payload.name or names.get(normalized, normalized)
        return workspace_db.upsert_candidate(
            list_id=list_id,
            symbol=normalized,
            name=name,
            source_run_id=payload.source_run_id,
            status=payload.status,
            note=payload.note,
        )
    except ValueError as exc:
        _value_error(exc)


@router.delete(
    "/candidate-lists/{list_id}/candidates/{symbol}",
    response_model=DeleteResponse,
)
def delete_candidate(list_id: str, symbol: str) -> DeleteResponse:
    try:
        normalized = watchlist._normalize_symbol(symbol)
    except ValueError as exc:
        _value_error(exc)
    return DeleteResponse(deleted=workspace_db.remove_candidate(list_id, normalized))


@router.get("/jobs", response_model=list[WorkspaceJob])
def jobs(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[WorkspaceJob]:
    return workspace_db.list_jobs(limit=limit)


@router.get("/jobs/{job_id}", response_model=WorkspaceJob)
def job(job_id: str) -> WorkspaceJob:
    item = workspace_db.get_job(job_id)
    if item is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "job_not_found",
                "message": f"任务不存在: {job_id}",
                "hint": None,
            },
        )
    return item


@router.get("/jobs/{job_id}/events", response_class=StreamingResponse)
def job_events(job_id: str) -> StreamingResponse:
    if workspace_db.get_job(job_id) is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "job_not_found",
                "message": f"任务不存在: {job_id}",
                "hint": None,
            },
        )
    return StreamingResponse(
        job_service.iter_job_events(job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
