"""共用现有逐股财报缓存，同步时只请求所选字段涉及的来源。"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from kan.core.dossier import Filing, build_subject
from kan.domain.dossier import (
    DOSSIER_FIELDS,
    DossierReport,
    DossierRequest,
    DossierSource,
)
from kan.domain.research import ResearchDimension

if TYPE_CHECKING:
    import pandas as pd


def _sync(codes: list[str], sources: set[str]) -> dict[tuple[str, str], str]:
    from kan.data import financial_statements, fundamentals

    failures = {}
    if "fina_indicator" in sources:
        ready = fundamentals.fetch_fundamentals(codes)
        failures.update({(code, "fina_indicator"): "unavailable" for code in codes if code not in ready})
    dimensions = {ResearchDimension(source) for source in sources if source != "fina_indicator"}
    if dimensions:
        ready_statements, errors = financial_statements.fetch_financial_statements(codes, dimensions=dimensions)
        for code in codes:
            for source in dimensions:
                if (code, source) not in ready_statements:
                    failure = errors.get((code, source))
                    failures[code, source.value] = failure.kind.value if failure else "unavailable"
    return failures


def _filings(frame: pd.DataFrame, code: str, source: str, fields: list[str]) -> list[Filing]:
    import pandas as pd

    from kan.data.tushare import _normalize_symbol_to_ts

    if not frame.columns.is_unique or "end_date" not in frame or not {"ann_date", "f_ann_date"}.intersection(frame):
        raise ValueError("缺少报告期或公告日")
    if source != "fina_indicator":
        if not {"ts_code", "report_type"}.issubset(frame):
            raise ValueError("无法核对证券代码或合并报表类型")
        frame = frame.loc[(frame.ts_code == _normalize_symbol_to_ts(code)) & (frame.report_type.astype(str) == "1")]
        if frame.empty:
            raise ValueError("没有对应股票的合并报表")
    raw = frame.reindex(columns=["end_date", "ann_date", "f_ann_date", *fields]).copy()
    for key in ("end_date", "ann_date", "f_ann_date"):
        # 数字 YYYYMMDD 不能被 pandas 当作 Unix 纳秒。
        values = raw[key].astype("string")
        valid = values.str.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{8}")
        parsed = pd.to_datetime(values.where(valid).str.replace("-", "", regex=False), format="%Y%m%d", errors="coerce")
        raw = raw.loc[values.isna() | parsed.notna()].copy()
        raw[key] = parsed.dt.date
    for key in fields:
        raw[key] = pd.to_numeric(raw[key], errors="coerce")
    rows = []
    for period, announcement, actual, *items in raw.itertuples(index=False, name=None):
        dates = [d for d in (announcement, actual) if not pd.isna(d)]
        if pd.isna(period) or not dates:
            continue
        # 任一日期晚于另一日期时采用较晚者，避免把修订或较晚披露的记录提前。
        values = {field: float(v) if pd.notna(v) and math.isfinite(v) else None
                  for field, v in zip(fields, items, strict=True)}
        rows.append(Filing(source, period, max(dates), values))
    return rows


def _read(code: str, source: str, fields: list[str]) -> tuple[DossierSource, list[Filing]]:
    import pandas as pd

    from kan.data import financial_statements, fundamentals

    path = (fundamentals._cache_path(code) if source == "fina_indicator"
            else financial_statements.DATA_DIR / f"statement_{source}_{code}.parquet")
    if not path.is_file():
        return DossierSource(status="missing_cache"), []
    try:
        rows = _filings(pd.read_parquet(path), code, source, fields)
    except (OSError, ValueError, TypeError, OverflowError):
        return DossierSource(status="invalid_cache"), []
    return DossierSource(status="no_visible_rows"), rows


def run_dossier(request: DossierRequest, *, sync: bool = False) -> DossierReport:
    """按实际可见的报告期对齐所选字段，不拿各来源各自最新一条拼接。"""
    catalog = {field: DOSSIER_FIELDS[field] for field in request.fields}
    grouped: dict[str, list[str]] = {}
    for name, spec in catalog.items():
        grouped.setdefault(spec.source, []).append(name)
    failures = _sync(request.codes, set(grouped)) if sync and grouped else {}
    subjects = []
    for code in request.codes:
        statuses: dict[str, DossierSource] = {}
        filings: list[Filing] = []
        for source, fields in grouped.items():
            if (code, source) in failures:
                statuses[source] = DossierSource(status="sync_failed", failure=failures[code, source])
                continue
            statuses[source], rows = _read(code, source, fields)
            filings.extend(rows)
        subjects.append(build_subject(request, code, filings, statuses))
    notes = [
        "仅含截止日前已披露的记录，事件还须在此前发生。用户提供的事件未独立核验。",
    ]
    if grouped:
        notes.append("基于本机 TuShare 记录。披露日期取公告日和实际披露日较晚者。历史修订能否还原取决于来源保留的版本。")
        if request.view != "timeline":
            notes.append("差额按原单位计算，百分比之差为百分点。仅年内累计金额拆单季，比较基期缺失时省略对应差额。")
    return DossierReport(
        ok=any(item.timeline or any(row.values for row in item.periods or []) for item in subjects),
        as_of=request.as_of, fields=catalog if request.view != "timeline" else {},
        subjects=subjects, notes=notes, view=request.view,
    )
