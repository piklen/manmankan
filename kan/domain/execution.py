"""用户给定成本假设下的历史成交约束。金额为元，费率按基点输入。"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import Field

from kan.domain.market_study import StudyModel

_Bps = Annotated[float, Field(strict=True, ge=0, lt=10_000)]


ExitAt = Literal["close", "next_open"]


class ExecutionOptions(StudyModel):
    exit_at: ExitAt = Field(default="close", description="D+N 收盘或持满 N 场后的 D+N+1 开盘")

    shares: int = Field(strict=True, gt=0, le=1_000_000_000, description="单次独立样本的初始股数")
    max_participation_pct: float = Field(strict=True, gt=0, le=100, description="单边最多占当日成交股数的百分比")
    commission_bps: _Bps = Field(description="单边佣金，基点")
    min_commission: float = Field(strict=True, ge=0, le=1_000_000, description="每笔最低佣金，元")
    stamp_tax_bps: _Bps = Field(description="仅期末一侧的印花税，基点")
    slippage_bps: _Bps = Field(description="每侧滑点，按成交额折算的费用基点")
    transfer_bps: _Bps = Field(default=0, description="每侧过户费，基点")

    def exit_offset(self, window: int) -> int:
        return window + int(self.exit_at == "next_open")


class ExecutionPath(StudyModel):
    window: int
    status: Literal["complete", "blocked", "pending", "missing"]
    reason: str | None = None
    entry_date: dt.date | None = None
    exit_date: dt.date | None = None
    entry_open: float | None = Field(default=None, description="次日开盘原价")
    exit_at: ExitAt = "close"
    exit_open: float | None = Field(default=None, description="持满 N 场后次日开盘原价")
    holding_low_pct: float | None = Field(default=None, description="持有期最低复权价相对入场开盘的变化，含退出价，不含退出后的行情")
    exit_close: float | None = Field(default=None, description="窗口末收盘原价")
    equivalent_exit_shares: float | None = Field(default=None, description="按复权因子比率折算的期末等价股数")
    entry_commission: float | None = None
    exit_commission: float | None = None
    transfer_fee: float | None = None
    stamp_tax: float | None = None
    slippage: float | None = None
    gross_pct: float | None = Field(default=None, description="次日开盘到退出端点的复权变化（%）")
    net_pct: float | None = Field(default=None, description="相对含费用初始金额的净变化（%）")
    cost_pct: float | None = Field(default=None, description="毛变化减净变化（百分点）")


class ExecutionSummary(StudyModel):
    window: int
    total: int
    complete: int
    pending: int
    missing: int
    blocked: int
    missing_dates: list[dt.date] = Field(default_factory=list, description="缺证据的端点交易日")
    blocked_reasons: dict[str, int]
    missing_reasons: dict[str, int]
    mean_gross_pct: float | None
    mean_net_pct: float | None
    mean_cost_pct: float | None
    positive_ratio_pct: float | None = Field(description="净变化为正的样本占完整模拟样本的百分比")
