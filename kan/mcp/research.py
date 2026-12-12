"""每个 MCP 服务实例独立持有短期研究结果。只有显式交给本机网页时才持久保存。"""
from __future__ import annotations

from dataclasses import dataclass
from secrets import token_hex
from threading import Lock
from time import monotonic
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from kan.domain.condition_audit import AuditTraceQuery
from kan.domain.programs import ProgramResult, ResearchProgram
from kan.service import programs
from kan.service.audit_capture import AuditCapture, AuditSnapshot
from kan.service.local_programs import save_local_program
from kan.service.program_views import PageView, ReportView, research_guide, result_page, result_view
from kan.service.replay import read_result, result_receipt

_LIMIT = 128 * 1024**2
_TTL = 30 * 60


class ProgramInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)
    catalog: Literal["program", "functions", "examples", programs.ProgramSection] | None = Field(
        default=None, description="单传此项。program 查完整输入结构，functions 查函数，examples 查模板，其他值只查对应的分析。",
    )
    program: dict[str, Any] | None = Field(default=None, description="研究定义。event 必填，空参数 {} 查看最短校验示例。")
    view: Literal["check", "plan", "freeze_scope", ReportView] = Field(
        default="brief", description="默认概览可追问。check 校验，plan 查缺口，freeze_scope 固定范围。其他视图只读一次，不保留临时结果。",
    )
    sync: bool = Field(default=False, description="仅运行时明确补齐所需资料。默认只读。")


class ReplayInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)
    run_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$", description="本实例最近一次或之前的临时研究编号")
    record: dict[str, Any] | None = Field(default=None, description="或传入已保存的完整结果对象。不能传路径。")
    view: Literal["definition", "verify", "forget", PageView, ReportView] = Field(
        default="brief", description="current、events、codes 分页。definition 取原定义。verify 才复算。forget 释放临时结果。",
    )
    offset: int = Field(default=0, ge=0, description="翻页起点，仅用于 current、codes 和 events。")
    limit: int = Field(default=10, ge=1, le=100)
    codes: list[Annotated[str, Field(pattern="^[0-9]{6}$")]] | None = Field(default=None, min_length=1, max_length=50)
    trace: dict[str, Any] | None = Field(default=None, description="追问条件贡献。如 {\"status\":\"removed\",\"window\":3,\"outcome\":\"positive\",\"limit\":5}。分页参数写在 trace 中。")
    send_to_web: bool = Field(default=False, description="用户明确要求时，将本次原结果和所指定追溯项保存在本机研究列表。仅 stdio 可写。")


@dataclass(frozen=True)
class _Run:
    expires: float
    result: bytes
    snapshot: AuditSnapshot | None

    @property
    def size(self) -> int:
        return len(self.result) + (self.snapshot.nbytes if self.snapshot else 0)


class ResearchSession:
    """临时编号不跨服务实例通用。限制结果和追问数组的合计字节，超限优先保留原结果。"""

    def __init__(self, *, allow_save: bool = False, max_bytes: int = _LIMIT) -> None:
        self._allow_save = allow_save
        self._max_bytes = max_bytes
        self._runs: dict[str, _Run] = {}
        self._lock = Lock()

    def _expire(self) -> None:
        now = monotonic()
        for key, item in list(self._runs.items()):
            if item.expires <= now:
                del self._runs[key]

    def _remember(self, result: ProgramResult, capture: AuditCapture) -> dict[str, Any]:
        brief = result_view(result, "brief")
        payload = result.model_dump_json().encode()
        snapshot = capture.snapshot
        if len(payload) > self._max_bytes:
            brief["follow_up"] = {"available": False, "reason": "结果超过本机暂存上限，请缩小范围、减少明细或用 CLI --save-run 保存。"}
            return brief
        if snapshot and snapshot.nbytes + len(payload) > self._max_bytes:
            snapshot = None
        key = token_hex(16)
        with self._lock:
            self._expire()
            run = _Run(monotonic() + _TTL, payload, snapshot)
            while self._runs and (len(self._runs) >= 4 or sum(r.size for r in self._runs.values()) + run.size > self._max_bytes):
                del self._runs[next(iter(self._runs))]
            self._runs[key] = run
        views = ["current", "codes", "definition", "summary", "counts", "full", "verify", "forget"]
        if not result.program.analysis_only:
            views.append("events")
        if info := result.analysis:
            views.extend(k for k in get_args(programs.ProgramSection) if k not in ("analysis", "trace") and getattr(info, k))
            if info.audit and info.audit.trace:
                views.append("trace")
            views.append("analysis")
        follow: dict[str, Any] = {
            "available": True, "tool": "kan_replay", "views": views, "ttl_seconds": _TTL,
            "send_to_web_available": self._allow_save, "dynamic_trace": snapshot is not None,
        }
        if snapshot is not None:
            follow["example"] = {"run_id": key, "trace": {"status": "removed", "limit": 5}}
        elif result.analysis and result.analysis.audit:
            follow["trace_limit"] = "逐股追溯数据超过暂存上限。可缩短回看期或执行前指定 analysis.audit.trace。"
        else:
            follow["example"] = {"run_id": key, "view": "current", "limit": 5}
        brief.update(run_id=key, follow_up=follow)
        return brief

    def program(self, data: dict[str, Any]) -> dict[str, Any]:
        if not data:
            return research_guide(mcp=True)
        opts = ProgramInput.model_validate(data)
        if opts.catalog:
            if len(data) != 1:
                raise ValueError("catalog 只用于单独查询定义")
            if opts.catalog == "program":
                return ResearchProgram.model_json_schema()
            if opts.catalog == "functions":
                return {"bars": sorted(programs.BARS), "functions": programs.FUNCTIONS}
            if opts.catalog == "examples":
                return {"examples": [e.model_dump(mode="json", exclude_defaults=True) for e in programs.program_examples()]}
            return programs.report_schema(opts.catalog)
        if opts.program is None:
            raise ValueError("请提供 program 对象，查询目录请使用空参数 {}")
        program = ResearchProgram.model_validate(opts.program)
        if opts.view in ("check", "plan", "freeze_scope") and opts.sync:
            raise ValueError(f"{opts.view} 不可联网。仅在执行程序时单独传 sync=true。")
        if opts.view == "check":
            return {"valid": True, "program": program.model_dump(mode="json", exclude_defaults=True)}
        if opts.view == "plan":
            return programs.plan_program(program).model_dump(mode="json")
        if opts.view == "freeze_scope":
            return programs.freeze_program_scope(program).model_dump(mode="json")
        if opts.view == "brief":
            capture = AuditCapture(max_bytes=self._max_bytes)
            result = programs.run_program(program, sync=opts.sync, capture=capture)
            return self._remember(result, capture)
        if opts.view != "full" and opts.view != "summary" and opts.view != "counts":
            programs.check_section(program, opts.view, False)
        return result_view(programs.run_program(program, sync=opts.sync), opts.view)

    def replay(self, data: dict[str, Any]) -> dict[str, Any]:
        opts = ReplayInput.model_validate(data)
        if (opts.record is None) == (opts.run_id is None):
            raise ValueError("请提供 run_id 或完整 record，二选一")
        if opts.send_to_web and (not self._allow_save or not opts.run_id):
            raise ValueError("只有本机 stdio 内的临时研究可以留到网页。完整文件请在网页直接导入。")
        if opts.view not in ("current", "codes", "events") and {"codes", "offset", "limit"} & data.keys():
            raise ValueError("分页和代码筛选仅用于 current、events、codes，查反例请将这些参数放入 trace")
        if opts.trace is not None and opts.view not in ("brief", "trace"):
            raise ValueError("动态追溯只能单独传 trace 或配合 view=trace")
        if opts.send_to_web and opts.view not in ("brief", "trace"):
            raise ValueError("请单独传 send_to_web 或同时指定 trace，网页始终保留完整结果。")
        snapshot = None
        if opts.run_id:
            with self._lock:
                self._expire()
                run = self._runs.get(opts.run_id)
                if run is None:
                    raise ValueError("临时研究已释放、过期或来自其他实例。请重新调用 kan_program，或传入已保存的完整 record。")
                if opts.view == "forget":
                    del self._runs[opts.run_id]
                    return {"forgotten": True}
            result = ProgramResult.model_validate_json(run.result)
            snapshot = run.snapshot
        else:
            if opts.view == "forget":
                raise ValueError("forget 只能用于临时编号")
            assert opts.record is not None
            result = read_result(opts.record)

        if opts.trace is not None:
            if snapshot is None:
                raise ValueError("没有可动态查询的追溯数据。已保存的反例用 view=trace 读取，新问题请用原定义重跑。")
            assert result.program.analysis and result.program.analysis.audit
            assert result.analysis and result.analysis.audit
            query = AuditTraceQuery.model_validate({"limit": 5, **opts.trace})
            page = snapshot.query(query)
            # 每次都从原结果重建，查询不会改变其他追问的条件。
            result.program.analysis.audit.trace = query
            result.analysis.audit.trace = page
            output = result_view(result, "trace")
            output["query"] = query.model_dump(mode="json", exclude_none=True)
            end = page.offset + len(page.rows)
            output["next_offset"] = end if end < page.total else None
        elif opts.view == "current" or opts.view == "events" or opts.view == "codes":
            output = result_page(result, opts.view, offset=opts.offset, limit=opts.limit, codes=opts.codes)
        elif opts.view == "definition":
            output = result.program.model_dump(mode="json", exclude_defaults=True)
            output["as_of"] = result.as_of.isoformat()
        elif opts.view == "verify":
            output = result_receipt(result, verify=True)
        else:
            output = result_view(result, opts.view)
        if opts.send_to_web:
            output["saved"] = save_local_program(result).model_dump(mode="json")
        return output
