"""将用户指定的研究结果留在本机工作台，网页只读原证据，不触发重算。"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import cast
from uuid import uuid4

from pydantic import TypeAdapter

from kan.domain.market_study import StudyModel
from kan.domain.programs import ProgramResult
from kan.storage import workspace_db

_INDEX = "programs:index"
_RECORD = "programs:run:"


class LocalProgram(StudyModel):
    id: str
    saved_at: datetime
    title: str
    as_of: date
    matched: int
    events: int
    engine_version: str | None


_ROWS = TypeAdapter(list[LocalProgram])


def save_local_program(result: ProgramResult) -> LocalProgram:
    record = LocalProgram(
        id=uuid4().hex, saved_at=datetime.now(UTC), as_of=result.as_of, title=result.program.title,
        matched=result.coverage.matched, events=result.coverage.events, engine_version=result.engine_version,
    )
    # 工作台字典按键排序。公式步骤有引用顺序，按原文存放以保留依赖关系。
    payload = result.model_dump_json()
    with workspace_db.transaction() as conn:
        index = workspace_db.get_state(_INDEX, conn=conn) or {"items": []}
        workspace_db.put_state(_RECORD + record.id, {"result": payload}, conn=conn)
        items = cast(list[object], index["items"])
        items.insert(0, record.model_dump(mode="json"))
        workspace_db.put_state(_INDEX, index, conn=conn)
    return record


def local_programs() -> list[LocalProgram]:
    index = workspace_db.get_state(_INDEX) or {"items": []}
    return _ROWS.validate_python(index["items"])


def local_program(record_id: str) -> ProgramResult:
    if not re.fullmatch(r"[0-9a-f]{32}", record_id):
        raise ValueError("无效的本机研究编号")
    stored = workspace_db.get_state(_RECORD + record_id)
    if stored is None:
        raise ValueError("当前工作台没有这份研究，请刷新列表或检查数据目录")
    result = ProgramResult.model_validate_json(cast(str, stored["result"]))
    result.program.as_of = result.as_of
    return result
