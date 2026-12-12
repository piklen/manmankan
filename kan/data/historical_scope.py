"""按交易日还原研究范围。保留退市成员，名称与行业只在各自的有效区间内使用。"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from kan.data import tushare
from kan.data.universe import _cache_complete
from kan.storage.paths import DATA_DIR, atomic_write_parquet

if TYPE_CHECKING:
    from kan.domain.programs import ResearchProgram, SourcePlan


@dataclass
class HistoricalScope:
    codes: list[str]
    active: np.ndarray
    names: np.ndarray
    industries: np.ndarray
    excluded_st: int
    warnings: list[str]


_FIELDS = {
    "stock_basic": "ts_code,list_date,delist_date,list_status",
    "namechange": "ts_code,start_date,end_date,name,ann_date",
    "index_member_all": "ts_code,in_date,out_date,l1_name",
}
_PAGE = 2000


def _fetch(api: str, token: str, endpoint: str, **params: str) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    offset = 0
    while True:
        query = dict(params) if api == "stock_basic" else {**params, "offset": offset, "limit": _PAGE}
        data, error = tushare._post_tushare_api(
            endpoint, token, api, query, _FIELDS[api], allow_transport_retries=False,
        )
        if data is None:
            raise ValueError(f"历史名册 {api} 获取失败，{error.msg if error else '未返回资料'}")
        fields = data.get("fields") or []
        if not set(_FIELDS[api].split(",")) <= set(fields) or len(set(fields)) != len(fields):
            raise ValueError(f"历史名册 {api} 缺少字段或字段重复")
        page = pd.DataFrame(data.get("items") or [], columns=fields)[_FIELDS[api].split(",")]
        more = data.get("has_more") not in (None, False, "false", "0") or any(
            int(data.get(key) or 0) > offset + len(page) for key in ("count", "total")
        )
        if api == "stock_basic":
            if more or not page["list_status"].eq(params["list_status"]).all():
                raise ValueError("历史上市状态与请求不符或未完整返回")
            return page
        if page.empty and (more or not offset):
            raise ValueError(f"历史名册 {api} 返回空页")
        if not more and (len(page) < _PAGE or data.get("has_more") is False):
            rows.append(page)
            break
        # 曾用名按生效日倒序，同日内分页顺序不稳定。最后一天整组留到下一页。
        if api == "namechange":
            dates = page["start_date"]
            if not dates.is_monotonic_decreasing:
                raise ValueError("曾用名未按生效日倒序返回，无法确认分页完整")
            page = page.loc[dates.ne(dates.iloc[-1])]
        if page.empty or offset + len(page) > 200_000 or (rows and page.equals(rows[-1])):
            raise ValueError(f"历史名册 {api} 分页未前进")
        rows.append(page)
        offset += len(page)
    frame = pd.concat(rows, ignore_index=True)
    if frame.duplicated().any():
        raise ValueError(f"历史名册 {api} 分页出现重复，无法确认完整性")
    return frame


def _download() -> pd.DataFrame:
    token, endpoint = tushare._resolve_config()
    if not token:
        raise ValueError("请配置可访问历史上市、曾用名和申万成分的行情来源，或导入完整历史名册")
    listings = [_fetch("stock_basic", token, endpoint, list_status=s) for s in ("L", "D", "P")]
    if not _cache_complete([(str(s)[:6], "") for s in listings[0].ts_code.unique()]) or listings[1].empty:
        raise ValueError("历史名册缺少完整上市或退市记录")
    frames = [
        *listings, _fetch("namechange", token, endpoint),
        *[_fetch("index_member_all", token, endpoint, is_new=new) for new in ("Y", "N")],
    ]
    raw = pd.concat([frame for frame in frames if not frame.empty], ignore_index=True)
    raw["through"] = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    return raw


def _validated(raw: pd.DataFrame) -> date:
    columns = {key for fields in _FIELDS.values() for key in fields.split(",")}
    if raw.empty or not (columns | {"through"}) <= set(raw) or raw["through"].nunique(dropna=False) != 1:
        raise ValueError("历史名册字段不完整")
    if not raw.ts_code.str.fullmatch(r"[A-Z0-9]+\.(?:SH|SZ|BJ)", na=False).all():
        raise ValueError("历史名册含无效证券代码")
    if not {"L", "D"} <= set(raw.list_status.dropna()):
        raise ValueError("历史名册缺少上市或退市状态")
    if raw.loc[raw.list_status.eq("D"), "delist_date"].isna().any():
        raise ValueError("历史名册缺少退市日期")
    for field, start, end in (
        ("list_status", "list_date", "delist_date"),
        ("name", "start_date", "end_date"),
        ("l1_name", "in_date", "out_date"),
    ):
        if not raw[start].notna().any() or not raw[field].notna().equals(raw[start].notna()):
            raise ValueError(f"历史名册缺少 {field} 或 {start}")
        if (raw[start] > raw[end]).any():
            raise ValueError(f"历史名册 {field} 日期区间无效")
    for key in ("list_date", "delist_date", "start_date", "end_date", "ann_date", "in_date", "out_date"):
        dates = raw[key].dropna()
        if not dates.empty and not dates.str.fullmatch(r"[0-9]{8}").all():
            raise ValueError(f"历史名册 {key} 日期格式无效")
        pd.to_datetime(dates, format="%Y%m%d", errors="raise")
    return date.fromisoformat(raw.through.iloc[0])


def _read(cutoff: date, sync: bool) -> tuple[pd.DataFrame | None, date | None]:
    path = DATA_DIR / "historical_scope.parquet"
    if path.exists():
        try:
            raw = pd.read_parquet(path)
            through = _validated(raw)
            if through >= cutoff or not sync:
                return raw, through
        except (OSError, TypeError, ValueError) as exc:
            if not sync:
                raise ValueError("本机历史名册无效，请显式同步更新") from exc
    if not sync:
        return None, None
    raw = _download()
    through = _validated(raw)
    atomic_write_parquet(raw, path)
    return raw, through


def plan_historical_scope(program: ResearchProgram, points: list[date]) -> list[SourcePlan]:
    from kan.domain.programs import SourcePlan

    if program.historical_scope is None:
        return []
    through: date | None
    if program.historical_scope.periods:
        source, through = "historical_scope/periods", points[-1]
    else:
        source = "historical_scope/stock_basic+namechange+index_member_all"
        _, through = _read(points[-1], False)
    return [SourcePlan(
        source=source, sessions=len(points), first_date=points[0], last_date=points[-1],
        missing_dates=[day for day in points if not through or day > through],
    )]


def _put(target: np.ndarray, i: int, left: int, right: int, value: str) -> None:
    # 同日两条有效记录互相矛盾时保留未知，不能按文件行顺序挑选。
    cells = target[i, left:right]
    cells[:] = np.where(pd.isna(cells) | (cells == value), value, "")


def resolve_historical_scope(program: ResearchProgram, points: list[date], *, sync: bool) -> HistoricalScope:
    options = program.historical_scope
    if options is None or program.universe == "personal" or program.frozen_scope:
        raise ValueError("历史名册只支持全市场或指定代码，不能搭配固定范围")
    dates = [d.strftime("%Y%m%d") for d in points]
    requested = set(program.codes)
    warnings = []
    intervals: list[tuple[str, int, int]] = []
    raw = None
    if options.periods:
        for row in options.periods:
            intervals.append((row.code, bisect_left(points, row.start), bisect_right(points, row.end or date.max)))
        warnings.append("历史范围取自导入名册，仅在填写的有效区间内参与计算。")
    else:
        raw, through = _read(points[-1], sync)
        if raw is None or through is None or through < points[-1]:
            raise ValueError("缺少覆盖截止日的历史名册，请显式同步或导入完整历史名册")
        warnings.append(f"历史范围按 {through} 获取的上市、曾用名与申万一级行业区间还原，源数据可能事后修订。")
        listings = raw.loc[raw.list_status.notna(), ["ts_code", "list_date", "delist_date"]]
        for ts_code, listed, delisted in listings.itertuples(index=False, name=None):
            left = bisect_left(dates, listed)
            right = bisect_left(dates, delisted) if pd.notna(delisted) else len(points)
            if left >= right:
                continue
            code = ts_code.split(".")[0]
            if len(code) != 6 or not code.isascii() or not code.isdigit():
                warnings.append("部分历史证券代码无法映射到六位代码，已排除。")
                continue
            intervals.append((code, left, right))

    codes = sorted({
        code for code, left, right in intervals
        if left < right and (not requested or code in requested) and program.includes_board(code)
    })
    index = {code: i for i, code in enumerate(codes)}
    active = np.zeros((len(codes), len(points)), dtype=bool)
    names = np.full(active.shape, None, dtype=object)
    industries = np.full(active.shape, None, dtype=object)
    for j, (code, left, right) in enumerate(intervals):
        if code not in index:
            continue
        i = index[code]
        active[i, left:right] = True
        if options.periods:
            row = options.periods[j]
            names[i, left:right] = row.name
            industries[i, left:right] = row.industry

    if raw is not None:
        for field, start, end, target in (
            ("name", "start_date", "end_date", names), ("l1_name", "in_date", "out_date", industries),
        ):
            rows = raw.loc[raw[field].notna(), ["ts_code", start, end, field, "ann_date"]]
            for ts_code, begin, finish, value, ann in rows.itertuples(index=False, name=None):
                code = ts_code.split(".")[0]
                if code not in index:
                    continue
                if pd.notna(ann):
                    begin = max(begin, ann)
                left = bisect_left(dates, begin)
                right = bisect_right(dates, finish) if pd.notna(finish) else len(points)
                if left < right:
                    _put(target, index[code], left, right, value)
    names[names == ""] = None
    industries[industries == ""] = None
    missing_names = pd.isna(names) | (names == np.asarray(codes, dtype=object)[:, None])
    missing_industry = pd.isna(industries)
    if missing := int((active & missing_industry).sum()):
        warnings.append(f"{missing} 个上市股票日缺少明确行业，未参与行业内对照。")
    if missing := int((active & missing_names).sum()):
        message = "排除 ST 时不纳入范围" if program.exclude_st else "仅显示代码"
        warnings.append(f"{missing} 个上市股票日缺少明确历史简称，{message}。")
    if program.industries:
        active &= np.isin(np.where(missing_industry, "未分类", industries), program.industries)
    excluded = 0
    if program.exclude_st:
        is_st = np.frompyfunc(lambda x: bool(x and program.excludes_name(x)), 1, 1)(names).astype(bool)
        excluded = int((active[:, -1] & is_st[:, -1]).sum())
        active &= ~(is_st | missing_names)
    names = np.where(missing_names, np.asarray(codes, dtype=object)[:, None], names)
    keep = np.asarray(active.any(axis=1))
    return HistoricalScope(
        [s for i, s in enumerate(codes) if keep[i]], active[keep], names[keep], industries[keep], excluded, warnings,
    )
