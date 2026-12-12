"""本地重读完整研究结果或按原截止日复算。不跟随文件内的路径或链接。"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import ValidationError

from kan.domain.programs import ProgramResult, ResearchProgram
from kan.service.programs import ProgramSection, program_output, run_program


def read_result(data: dict[str, Any]) -> ProgramResult:
    """CLI 额外列出 matched_codes；网页结果直接来自 ProgramResult。"""
    try:
        result = ProgramResult.model_validate({k: v for k, v in data.items() if k != "matched_codes"})
    except ValidationError as exc:
        field = (exc.errors(include_input=False, include_url=False)[0]["loc"] or ("program",))[0]
        raise ValueError(f"无法读取完整研究结果，请核对 {field}。不能使用摘要、单项报告或程序定义。") from None
    scope = set(result.scope_codes)
    coverage = result.coverage
    codes = [row.symbol for row in result.current]
    if (len(scope) != len(result.scope_codes) or len(scope) != coverage.total
            or coverage.total != coverage.evaluated + coverage.missing
            or coverage.matched > coverage.evaluated or coverage.matched != len(codes)
            or len(set(codes)) != len(codes) or not scope.issuperset(codes)
            or ("matched_codes" in data and data["matched_codes"] != codes)
            or any(row.date != result.as_of for row in result.current)):
        raise ValueError("截止日名单、覆盖或范围不一致，请使用原始完整结果")
    if (result.first_date > result.as_of or coverage.events < len(result.events)
            or any(not result.first_date <= row.date <= result.as_of for row in result.events)):
        raise ValueError("历史事件的日期或数量与研究结果不一致")
    opts = result.program.analysis
    for key in ("audit", "profiles", "factors", "similar", "segments"):
        if bool(getattr(opts, key, None)) != bool(getattr(result.analysis, key, None)):
            raise ValueError(f"专项分析缺失或与程序不符 · {key}")
    # 无指定截止日的原始请求在其他日期重放时也只计算到当次实际收盘。
    result.program = ResearchProgram.model_validate({**result.program.model_dump(), "as_of": result.as_of})
    return result


def _digest(data: Any) -> str:
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _fingerprints(result: ProgramResult) -> dict[str, str]:
    # 除软件版本外逐区块比较。返回的代码、分页和提示有变化时同样报告。
    values = result.model_dump(mode="json", exclude={"engine_version"})
    values["program"]["as_of"] = result.as_of.isoformat()
    return {key: _digest(value) for key, value in values.items()}


def result_receipt(result: ProgramResult, *, verify: bool = False) -> dict[str, Any]:
    """指纹核对本次返回的证据；不是行情快照或数字签名。"""
    original = _fingerprints(result)
    output: dict[str, Any] = {
        "as_of": result.as_of.isoformat(), "first_date": result.first_date.isoformat(),
        "engine_version": result.engine_version, "revision": result.program.note.revision if result.program.note else None,
        "coverage": result.coverage.model_dump(mode="json"), "program_sha256": original["program"],
        "result_sha256": _digest(original), "truncated": result.truncated,
        "warnings": result.warnings,
    }
    if verify:
        pinned = ResearchProgram.model_validate({**result.program.model_dump(), "as_of": result.as_of})
        rerun = run_program(pinned, sync=False)
        current = _fingerprints(rerun)
        changed = [key for key, digest in original.items() if digest != current[key]]
        output.update(
            identical=not changed, changed=changed, rerun_engine_version=rerun.engine_version,
            rerun_sha256=_digest(current), rerun_coverage=rerun.coverage.model_dump(mode="json"),
            rerun_warnings=rerun.warnings,
        )
    return output


def replay_output(
    data: dict[str, Any], *, verify: bool = False, definition: bool = False,
    report: ProgramSection | None = None, summary: bool = False, counts_only: bool = False,
) -> dict[str, Any]:
    """默认只取摘要标识。需要复算时显式传 verify，禁止触发同步。"""
    if sum((verify, definition, bool(report), summary)) > 1 or (counts_only and (verify or definition)):
        raise ValueError("复算、提取程序、单项报告和摘要请分别使用。仅计数可配合单项报告。")
    result = read_result(data)
    if definition:
        return result.program.model_dump(mode="json", exclude_defaults=True)
    if report or summary or counts_only:
        return program_output(result, report=report, summary=summary, counts_only=counts_only)
    return result_receipt(result, verify=verify)
