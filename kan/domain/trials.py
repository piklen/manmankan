"""同一条研究问题的参数轴与时间外检验。"""
from __future__ import annotations

import math
from datetime import date
from itertools import product

from pydantic import Field, model_validator

from kan.domain.market_study import StudyModel


class Sweep(StudyModel):
    axes: dict[str, list[int | float]] = Field(min_length=1, max_length=6, description="每个名称对应一组数值，按输入顺序取笛卡尔积。第一组为主程序。")
    validation_start: date | None = Field(default=None, description="从此交易日开始单列验证样本，跨界价格路径剔除")

    @model_validator(mode="before")
    @classmethod
    def numeric(cls, raw):
        if isinstance(raw, dict) and isinstance(raw.get("axes"), dict):
            for values in raw["axes"].values():
                if not isinstance(values, list) or not values or any(type(x) not in {int, float} for x in values):
                    raise ValueError("参数轴必须是非空数值列表")
                if len(set(values)) != len(values):
                    raise ValueError("同一参数的取值不能重复")
        return raw

    @model_validator(mode="after")
    def bounded(self) -> Sweep:
        if math.prod(map(len, self.axes.values())) > 64:
            raise ValueError("参数组合超过 64 组，请缩小范围或分批研究")
        return self

    def combinations(self) -> list[dict[str, int | float]]:
        return [dict(zip(self.axes, xs, strict=True)) for xs in product(*self.axes.values())]


class TrialWindow(StudyModel):
    window: int
    complete: int
    missing: int
    pending: int
    mean_return_pct: float | None
    positive_ratio_pct: float | None
    train_count: int
    train_mean_pct: float | None
    validation_count: int
    validation_mean_pct: float | None
    crossing: int = Field(description="完整但跨过验证起点的事件数，不计入前后两段")
    net_count: int
    mean_net_pct: float | None
    train_net_count: int
    train_net_pct: float | None
    validation_net_count: int
    validation_net_pct: float | None


class Trial(StudyModel):
    parameters: dict[str, int | float]
    evaluated: int
    matched: int
    events: int
    added_events: int
    removed_events: int
    windows: list[TrialWindow]


class Sensitivity(StudyModel):
    parameter: str
    window: int
    pairs: int
    mean_abs_change_pp: float | None
    max_abs_change_pp: float | None
    validation_pairs: int
    validation_mean_abs_change_pp: float | None


class SweepResult(StudyModel):
    validation_start: date | None
    trials: list[Trial]
    sensitivity: list[Sensitivity]
