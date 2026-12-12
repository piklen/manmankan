"""为同进程追问保留独立的条件追溯证据。调用方决定保留时长与总预算。"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import numpy as np

from kan.core.audit_trace import AuditSnapshot
from kan.core.forward_panel import ForwardPanel

if TYPE_CHECKING:
    from kan.service.program_report import ProgramPanel

__all__ = ["AuditCapture", "AuditSnapshot"]


def _copy(array: np.ndarray, *, tri_state: bool = False) -> np.ndarray:
    # 0、1、NaN 三值可以无损缩小。价格、因子和后续结果始终保留原精度。
    out = array.astype(np.float16) if tri_state else array.copy()
    out.flags.writeable = False
    return out


def _nbytes(view: AuditSnapshot) -> int:
    """按即将保留的数组估算，超限时不复制。历史名称和行业使用对象引用。"""
    total = view.eligible.nbytes + view.selected.nbytes + view.matches.size * 2
    total += sum(a.nbytes for a in (view.active, view.daily_names, view.daily_industries, view.previous_known)
                 if a is not None)
    total += sum(a.size * 2 if k in view.booleans else a.nbytes for k, a in view.values.items())
    total += sum(a.nbytes for a in view.counts.values())
    total += sum(a.nbytes for w in view.windows.values() for a in (w.returns, w.pending, w.missing, w.complete))
    return total


@dataclass
class AuditCapture:
    max_bytes: int = 128 * 1024**2
    snapshot: AuditSnapshot | None = field(default=None, init=False)

    def store(self, panel: ProgramPanel, matches: np.ndarray, selected: np.ndarray, rules: list[str]) -> None:
        view = AuditSnapshot.view(panel, matches, selected, rules)
        size = _nbytes(view)
        if size > self.max_bytes:
            return
        self.snapshot = replace(
            view, nbytes=size, eligible=_copy(view.eligible),
            active=_copy(view.active) if view.active is not None else None,
            daily_names=_copy(view.daily_names) if view.daily_names is not None else None,
            daily_industries=_copy(view.daily_industries) if view.daily_industries is not None else None,
            previous_known=_copy(view.previous_known) if view.previous_known is not None else None,
            matches=_copy(view.matches, tri_state=True), selected=_copy(view.selected),
            values={k: _copy(a, tri_state=k in view.booleans) for k, a in view.values.items()},
            counts={k: _copy(a) for k, a in view.counts.items()},
            windows={
                n: ForwardPanel(start=0, returns=_copy(w.returns), pending=_copy(w.pending),
                                missing=_copy(w.missing), complete=_copy(w.complete))
                for n, w in view.windows.items()
            },
        )
