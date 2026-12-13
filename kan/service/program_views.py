"""面向连续追问的程序视图。只描述已经计算的样本，不排序或推断缺失值。"""
from __future__ import annotations

from typing import Any, Literal

from kan import __version__
from kan.domain.programs import ProgramResult
from kan.service.programs import ProgramSection, program_output

ReportView = Literal["brief", "full", "summary", "counts", ProgramSection]
PageView = Literal["current", "events", "codes"]


def research_guide(*, mcp: bool) -> dict[str, Any]:
    """首屏给出能离线校验的最小调用，完整 schema 留给显式查询。"""
    example = {
        "event": "close > open", "lookback_days": 10, "sample_policy": "every",
        "metrics": {"变化": {"field": "change_pct"}}, "rules": {"收涨": "变化 > 0"},
        "paths": {"windows": [3]}, "analysis": {"only": True, "audit": {"rules": ["收涨"]}},
    }
    return {
        "package_version": __version__,
        "start": "先明确范围、日期和基础事件。示例仅演示语法。check 不读取行情，plan 预检缺口，默认只读本机。",
        "example": {"program": example, "view": "check"} if mcp else example,
        "analysis": {
            "audit": "按同批基础事件拆解条件贡献、重复和反例。被检条件不要提前写进 event。",
            "profiles": "走势分解、动能、个股与同行位置",
            "factors": "按日分组、相关与验证期，需 paths.windows",
            "similar": "按过去特征查同日或历史案例",
            "segments": "比较风格或带生效期的分组",
            "timeline": "逐日核对名单变化",
        },
        "tasks": {
            "trend": "条件筛选", "follow": "追踪原名单", "cohorts": "对照多批原池与分组",
            "dossier": "多季度财务与事件", "discover": "市场和行业分布",
        },
        "next": (
            ["kan_program 传 program 默认返回概览和临时 run_id。用 view=plan 预检，view=full 取完整结果。",
             "单传 catalog=audit 等查输入，program 查完整结构，functions 查公式。kan_schema(section=metrics) 查指标。",
             "kan_replay 传 run_id 查报告、分页和反例。用户要求留在网页时才传 send_to_web=true。",
             "其他任务在名称前加 kan_。已有趋势查询用 kan_trend_program 转为程序。"]
            if mcp else
            ["kan program - --check", "kan program study.json --plan",
             "kan program study.json --brief --save-run run.json", "kan replay run.json --report audit",
             "kan program --schema --report audit", "kan schema --section metrics --format json --compact",
             "kan ai --commands --format json"]
        ),
    }


def program_brief(result: ProgramResult) -> dict[str, Any]:
    """概览只给分母与有限条目，未返回部分标明数量，首屏不回传整份输入。"""
    program = result.program
    info = result.analysis
    brief: dict[str, Any] = {
        "engine_version": result.engine_version, "as_of": result.as_of.isoformat(),
        "first_date": result.first_date.isoformat(), "coverage": result.coverage.model_dump(),
        "basis": "historical" if program.historical_scope else "frozen" if program.frozen_scope else "current",
        "sample_policy": program.sample_policy,
        "price_basis": "signal_day" if program.daily_factors else "cutoff",
        "current": {"total": len(result.current), "preview": [r.symbol for r in result.current[:5]]},
        "events": {"generated": not program.analysis_only, "stored": len(result.events),
                   "offset": program.detail_offset, "total": result.coverage.events},
        "windows": [r.model_dump(include={"window", "complete", "pending", "missing", "positive",
                    "positive_ratio_pct", "mean_return_pct", "median_return_pct"}) for r in result.summaries],
        "warnings": result.warnings,
    }
    if program.analysis and program.analysis.sample_dates:
        brief["sample_dates"] = [d.isoformat() for d in program.analysis.sample_dates]
    if result.sweep:
        brief["trials"] = len(result.sweep.trials)
    if result.execution:
        brief["execution_windows"] = len(result.execution)
        brief["execution"] = [r.model_dump(mode="json") for r in result.execution]
        if program.execution:
            brief["assumptions"] = program.execution.model_dump()
    if info is None:
        return brief
    sections: dict[str, Any] = {}
    if info.audit:
        audit = info.audit
        sections["audit"] = {
            "rules": [r.name for r in audit.rules],
            **audit.overall.model_dump(exclude={"windows"}),
            "windows": [{
                "window": w.window, "positive_delta_pp": w.positive_delta_pp,
                "mean_delta_pp": w.mean_delta_pp,
                "known": w.known.model_dump(), "kept": w.kept.model_dump(), "removed": w.removed.model_dump(),
            } for w in audit.overall.windows],
        }
    if info.factors:
        sections["factors"] = {
            "total": len(info.factors.results),
            "preview": [
                r.model_dump(include={"field": True, "window": True, "period": True, "complete": True,
                                      "pending": True, "missing": True, "rank_ic": {"mean", "days"}})
                for r in info.factors.results[:4]
            ],
        }
    if info.profiles:
        p = info.profiles
        sections["profiles"] = {"selected": p.selected, "offset": p.offset, "returned": len(p.rows),
                                "industries": len(p.industries), "scope": p.scope.model_dump()}
    if info.similar:
        sections["similar"] = info.similar.model_dump(mode="json", exclude={"cases", "reference", "notes"})
    if info.segments:
        sections["segments"] = {"groups": len(info.segments.groups), "days": info.segments.days, "window": info.segments.window}
    if info.timeline:
        sections["timeline"] = {"days": len(info.timeline), "last": info.timeline[-1].model_dump(mode="json", exclude={"codes"})}
    for key in ("groups", "comparisons", "explanations", "common_summaries"):
        if entries := getattr(info, key):
            sections[key] = len(entries)
    brief["analysis"] = sections
    return brief


def result_view(result: ProgramResult, view: ReportView) -> dict[str, Any]:
    if view == "brief":
        return program_brief(result)
    if view == "summary" or view == "counts" or view == "full":
        return program_output(result, summary=view == "summary", counts_only=view == "counts")
    return program_output(result, report=view)


def result_page(
    result: ProgramResult, view: PageView, *, offset: int, limit: int, codes: list[str] | None = None,
) -> dict[str, Any]:
    """只在已返回的证据内翻页和匹配，不把截断的原始明细当作全体。"""
    if view == "events" and result.program.analysis_only:
        raise ValueError("原程序 analysis.only=true，未生成历史明细。查看条件证据请用 trace。")
    rows = result.events if view == "events" else result.current
    if codes is not None:
        wanted = set(codes)
        rows = [row for row in rows if row.symbol in wanted]
    page = rows[offset:offset + limit]
    output: dict[str, Any] = {
        "as_of": result.as_of.isoformat(), "view": view, "total": len(rows), "offset": offset,
        "next_offset": offset + len(page) if offset + len(page) < len(rows) else None,
        "rows": [r.symbol for r in page] if view == "codes" else [r.model_dump(mode="json") for r in page],
    }
    if view == "events":
        output.update(events_total=result.coverage.events, stored=len(result.events),
                      detail_offset=result.program.detail_offset, source_truncated=result.truncated)
    if codes:
        seen = {row.symbol for row in rows}
        output["absent_from_stored_rows"] = [c for c in codes if c not in seen]
    return output
