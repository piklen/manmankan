"""研究表达式。只解释已校验的算子，数值和条件都用 NaN 表示未知。"""
from __future__ import annotations

import ast
import keyword
import math
import operator
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

import numpy as np
import pandas as pd

from kan.core.returns import rolling_returns
from kan.core.swings import RELATIVE_TOLERANCE

BARS = {"open", "high", "low", "close", "volume"}
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_COMPARE = {ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le,
            ast.Eq: operator.eq, ast.NotEq: operator.ne}


@dataclass(frozen=True)
class Formula:
    tree: ast.expr
    boolean: bool
    history: int


@dataclass(frozen=True)
class Plan:
    rules: dict[str, Formula]
    event: Formula
    history: int
    uses_index: bool
    uses_industry: bool


def compile_program(
    metrics: Iterable[str], rules: dict[str, str], event: str, benchmark: str | None,
    parameters: dict[str, int | float] | None = None,
) -> Plan:
    """按依赖解析命名公式，拒绝循环、非字面量窗口、未来引用与类型混用。"""
    types = dict.fromkeys(BARS, (False, 0))
    compiled: dict[str, Formula] = {}
    active: set[str] = set()
    sources: set[str] = set()
    peers: set[str] = set()
    bindings = parameters or {}
    used: set[str] = set()

    class Bind(ast.NodeTransformer):
        # 参数只替换已解析的独立名称，绝不拼接任意公式文本。
        def visit_Name(self, node: ast.Name) -> ast.expr:
            if node.id in bindings:
                used.add(node.id)
                return ast.Constant(value=bindings[node.id])
            return node

    for name in [*metrics, *rules, *bindings]:
        if (not name.isidentifier() or keyword.iskeyword(name) or name.startswith("_") or len(name) > 64
                or unicodedata.normalize("NFKC", name) != name or name in types or name in _FUNCTIONS):
            raise ValueError(f"名称无效、保留或重复 · {name[:64]}")
        types[name] = (False, 0)

    def parse(label: str, source: str) -> Formula:
        if len(source) > 1024:
            raise ValueError(f"{label} · 公式最多 1024 个字符")
        try:
            node = ast.parse(source.strip(), mode="eval").body
            if bindings:
                node = Bind().visit(node)
            if sum(1 for _ in ast.walk(node)) > 128:
                raise ValueError("公式过长，请拆分为命名步骤")
            boolean, depth = infer(node)
        except (SyntaxError, RecursionError, OverflowError, UnicodeError) as exc:
            raise ValueError(f"{label} · 公式语法错误") from exc
        except ValueError as exc:
            raise ValueError(f"{label} · {exc}") from exc
        if depth > 1080:
            raise ValueError(f"{label} · 嵌套公式最多回看 1080 个交易日")
        return Formula(node, boolean, depth)

    def resolve(name: str) -> tuple[bool, int]:
        if name not in types:
            raise ValueError(f"未定义名称 {name}")
        if name in active:
            raise ValueError(f"循环引用 {name}")
        if name in rules and name not in compiled:
            active.add(name)
            formula = parse(name, rules[name])
            active.remove(name)
            compiled[name] = formula
            types[name] = (formula.boolean, formula.history)
        return types[name]

    def require(node: ast.expr, boolean: bool) -> int:
        kind, depth = infer(node)
        if kind != boolean:
            raise ValueError("需要条件表达式" if boolean else "需要数值表达式")
        return depth

    def infer(node: ast.expr) -> tuple[bool, int]:
        if isinstance(node, ast.Name):
            return resolve(node.id)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool) and math.isfinite(node.value):
            return False, 0
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            return False, max(require(node.left, False), require(node.right, False))
        if isinstance(node, ast.Compare) and all(type(op) in _COMPARE for op in node.ops):
            return True, max(require(x, False) for x in [node.left, *node.comparators])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.USub, ast.UAdd)):
            boolean = isinstance(node.op, ast.Not)
            return boolean, require(node.operand, boolean)
        if isinstance(node, ast.BoolOp):
            return True, max(require(x, True) for x in node.values)
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.keywords:
            raise ValueError("只允许指标、数字、算术、比较、逻辑及目录内的函数")
        fn, args = node.func.id, node.args
        spec = _FUNCTIONS.get(fn)
        if spec is None:
            raise ValueError(f"未知函数 {fn}")
        if spec.source is not None:
            sources.add(spec.source)
        if len(args) != len(spec.params):
            raise ValueError(f"请使用 {spec.signature(fn)}")
        if spec.source in {"scope", "industry"}:
            peers.add(ast.unparse(node))
            if len(peers) > 16:
                raise ValueError("每个程序最多使用 16 种横截面对照，请拆分研究范围或复用命名步骤")
        if spec.source == "index" and (not benchmark or benchmark.startswith("ETF:")):
            raise ValueError(f"{fn} 需要指定 benchmark 指数代码，例如 000300.SH")
        if spec.source == "etf" and (not benchmark or not benchmark.startswith("ETF:")):
            raise ValueError(f"{fn} 需要指定 ETF: 开头的 benchmark，例如 ETF:510300.SH")
        depths = []
        boolean = spec.output == "condition"
        n = 0
        for param, arg in zip(spec.params, args, strict=True):
            if param == "n":
                if (not isinstance(arg, ast.Constant) or type(arg.value) is not int
                        or not spec.minimum <= arg.value <= 360):
                    raise ValueError(f"{fn} 的窗口必须是 {spec.minimum}–360 的整数常量")
                n = arg.value
            elif spec.output == "same":
                boolean, depth = infer(arg)
                depths.append(depth)
            else:
                depths.append(require(arg, param in "ab"))
        return boolean, spec.history(depths, n)

    for name in rules:
        resolve(name)
    trigger = parse("event", event)
    if missing := bindings.keys() - used:
        raise ValueError(f"参数没有用于公式 · {sorted(missing)[0]}")
    if not trigger.boolean:
        raise ValueError("event 必须是条件表达式，例如 close > open")
    history = max([trigger.history, *(f.history for f in compiled.values())])
    return Plan(compiled, trigger, history, bool({"index", "etf"} & sources), "industry" in sources)


def _shift(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(x.shape, np.nan)
    out[:, n:] = x[:, :-n]
    return out


def _rolling(x: np.ndarray, n: int):
    # 每行一只股票。窗口必须连续完整，未知不折算成零。
    return pd.DataFrame(x.T).rolling(n, min_periods=n)


def _last_seen(b: np.ndarray, n: int) -> np.ndarray:
    days = np.arange(b.shape[1])
    marked = np.where(b == 1, days, np.where(b == 0, -1, np.nan))
    last = _rolling(marked, n).max().to_numpy().T
    return np.where(last >= 0, last, np.nan)


def _value_when(x: np.ndarray, b: np.ndarray, n: int) -> np.ndarray:
    # 要求条件窗口完整，仅核对最近成立日的数值，不用更早的值替代缺失。
    last = _last_seen(b, n)
    positions = np.where(np.isnan(last), 0, last).astype(np.intp)
    return np.where(np.isnan(last), np.nan, np.take_along_axis(x, positions, axis=1))


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, n: int) -> np.ndarray:
    previous = _shift(close, 1)
    ranges = np.maximum(high, previous) - np.minimum(low, previous)
    return _rolling(ranges, n).mean().to_numpy().T


def _dispersion(x: np.ndarray, n: int, y: np.ndarray | None = None) -> np.ndarray:
    """单序列求样本标准差，双序列求相关系数。直接去均值，避免大基数相消。"""
    out = np.full(x.shape, np.nan)
    windows = x.shape[1] - n + 1
    if windows <= 0:
        return out

    def centered(block: np.ndarray) -> np.ndarray:
        samples = np.lib.stride_tricks.sliding_window_view(block, n, axis=1)
        delta = np.subtract(samples, samples[..., :1], dtype=float)
        delta -= delta.mean(axis=2, keepdims=True)
        if y is not None:
            # 相关系数与量纲无关。先缩放再相乘避免溢出，常数列除以零保留未知。
            delta /= np.abs(delta).max(axis=2, keepdims=True)
        return delta

    # 按股票分批，每个去均值数组约 4 MiB，避免一次分配全市场 × 全历史 × 窗口。
    batch = max(1, (4 * 1024**2) // (8 * windows * n))
    for start in range(0, len(x), batch):
        rows = slice(start, start + batch)
        a = centered(x[rows])
        xx = np.einsum("ijk,ijk->ij", a, a)
        if y is None:
            out[rows, n - 1:] = np.sqrt(xx / (n - 1))
            continue
        b = centered(y[rows])
        yy = np.einsum("ijk,ijk->ij", b, b)
        xy = np.einsum("ijk,ijk->ij", a, b)
        corr = xy / np.sqrt(xx * yy)
        out[rows, n - 1:] = np.where(np.isfinite(corr), np.clip(corr, -1, 1), np.nan)
    return out


def _compare(x: np.ndarray, y: np.ndarray, op: ast.cmpop) -> np.ndarray:
    # 与价格路径同一相对误差，避免 10.00 到 10.10 的变化被判为不足 1%。
    close = np.abs(x - y) <= RELATIVE_TOLERANCE * np.maximum(np.abs(x), np.abs(y))
    result = _COMPARE[type(op)](np.where(close, y, x), y)
    return np.where(np.isfinite(x) & np.isfinite(y), result, np.nan)


def _cross(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.minimum(_shift(_compare(x, y, ast.LtE()), 1), _compare(x, y, ast.Gt()))


def _benchmark_return(prices: np.ndarray, n: int) -> np.ndarray:
    # 指数收盘及经因子调整的基金价格由上游区分，对齐后与个股共用收益口径。
    return rolling_returns(prices, np.isfinite(prices), n)


def _window_depth(depths: list[int], n: int) -> int:
    return max(depths, default=0) + max(0, n - 1)


def _prior_depth(depths: list[int], n: int) -> int:
    return max(depths, default=0) + max(1, n)


@dataclass(frozen=True)
class _Function:
    """x/y 为数值，a/b 为条件，末位 n 为整数常量。same 保留首参数类型。"""

    params: str
    description: str
    calculate: Callable[..., np.ndarray]
    output: Literal["number", "condition", "same"] = "number"
    history: Callable[[list[int], int], int] = _window_depth
    minimum: int = 1
    source: Literal["scope", "industry", "index", "etf", "bars"] | None = None
    min_peers: int = 1

    def signature(self, name: str) -> str:
        return f"{name}({','.join(self.params)})"


_FUNCTIONS = {
    "lag": _Function("xn", "n 个交易日前的数值或条件", _shift, "same", _prior_depth),
    "count": _Function("bn", "含今天的最近 n 日成立次数", lambda b, n: _rolling(b, n).sum().to_numpy().T),
    "every": _Function("bn", "最近 n 日是否每天成立", lambda b, n: _rolling(b, n).min().to_numpy().T, "condition"),
    "any_of": _Function("bn", "最近 n 日是否有一天成立", lambda b, n: _rolling(b, n).max().to_numpy().T, "condition"),
    "since": _Function("bn", "最近 n 日内最后一次成立距今天数，今天为 0，没有则未知",
                       lambda b, n: np.arange(b.shape[1]) - _last_seen(b, n)),
    "then": _Function("abn", "今天 b 成立且此前 n 日内 a 成立过，不含今天",
                      lambda a, b, n: np.minimum(_shift(_rolling(a, n).max().to_numpy().T, 1), b),
                      "condition", lambda depths, n: max(depths[0] + n, depths[1])),
    "cross_above": _Function("xy", "昨日 x ≤ y 且今天 x > y", _cross, "condition", _prior_depth),
    "cross_below": _Function("xy", "昨日 x ≥ y 且今天 x < y", lambda x, y: _cross(y, x), "condition", _prior_depth),
    "where": _Function("bxy", "条件 b 成立取 x，不成立取 y，未知则结果未知",
                       lambda b, x, y: np.where(np.isfinite(b), np.where(b == 1, x, y), np.nan)),
    "value_when": _Function("xbn", "最近 n 日内最后一次 b 成立时的 x，没有则未知", _value_when),
    "mean": _Function("xn", "最近 n 日算术平均", lambda x, n: _rolling(x, n).mean().to_numpy().T),
    "lowest": _Function("xn", "最近 n 日最低值", lambda x, n: _rolling(x, n).min().to_numpy().T),
    "highest": _Function("xn", "最近 n 日最高值", lambda x, n: _rolling(x, n).max().to_numpy().T),
    "sum_of": _Function("xn", "最近 n 日合计", lambda x, n: _rolling(x, n).sum().to_numpy().T),
    "median": _Function("xn", "最近 n 日中位数", lambda x, n: _rolling(x, n).median().to_numpy().T),
    "stdev": _Function("xn", "最近 n 日样本标准差，n ≥ 2", _dispersion, minimum=2),
    "corr": _Function("xyn", "最近 n 日皮尔逊相关系数，n ≥ 2，任一序列恒定则未知",
                      lambda x, y, n: _dispersion(x, n, y), minimum=2),
    "percentile": _Function("xn", "今天的值在最近 n 日中的百分位，0–100，并列取平均秩，n ≥ 2",
                            lambda x, n: (_rolling(x, n).rank(method="average").to_numpy().T - 1) * 100 / (n - 1),
                            minimum=2),
    "atr": _Function("n", "最近 n 日真实波幅的算术平均，价格单位，需 n+1 日行情",
                     _atr, history=_prior_depth, source="bars"),
    "abs": _Function("x", "绝对值", np.abs),
    "index_return": _Function("n", "benchmark 指数 n 日收盘涨跌幅（%）", _benchmark_return,
                              history=_prior_depth, source="index"),
    "etf_return": _Function("n", "ETF: 基准基金 n 日复权收盘涨跌幅（%）", _benchmark_return,
                            history=_prior_depth, source="etf"),
}


def _group_functions(group: Literal["scope", "industry"], label: str) -> dict[str, _Function]:
    return {
        f"{group}_excess": _Function("x", f"相对当日{label}中位数的差值",
                                    lambda frame: (frame - frame.median()).to_numpy(), source=group, min_peers=2),
        f"{group}_percentile": _Function("x", f"当日{label}百分位，0–100，并列取平均秩",
                                        lambda frame: ((frame.rank(method="average") - 1) * 100 / (frame.count() - 1)).to_numpy(),
                                        source=group, min_peers=2),
        # 先乘 100 再除，避免 29 / 100 * 100 落在 29 的左侧，改变筛选和分组。
        f"{group}_share": _Function("b", f"当日{label}可判断成员中 b 成立的占比（%）",
                                   lambda frame: (frame.sum() * 100 / frame.count()).to_numpy(), source=group),
        f"{group}_mean": _Function("x", f"当日{label}有效成员的算术平均",
                                  lambda frame: frame.mean().to_numpy(), source=group),
        f"{group}_rank": _Function("xb", f"当日{label}满足 b 的成员按 x 降序排名，并列取最小名次",
                                  lambda frame: frame.rank(ascending=False, method="min").to_numpy(), source=group),
    }


_FUNCTIONS.update(_group_functions("scope", "范围内"))
_FUNCTIONS.update(_group_functions("industry", "范围内同行业"))
FUNCTIONS = {spec.signature(name): spec.description for name, spec in _FUNCTIONS.items()}


def _relative(spec: _Function, industries: list[str | None] | np.ndarray, x: np.ndarray,
              selected: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    # 行业归属发生变化时切段，同一段内仍按矩阵计算，分母逐日剔除无效值。
    if isinstance(industries, np.ndarray):
        if spec.source == "industry":
            changes = np.flatnonzero(np.any(industries[:, 1:] != industries[:, :-1], axis=0)) + 1
            edges = [0, *changes.tolist(), x.shape[1]]
            out, counts = np.full(x.shape, np.nan), np.zeros(x.shape, dtype=np.uint16)
            for start, end in pairwise(edges):
                out[:, start:end], counts[:, start:end] = _relative(
                    spec, industries[:, start].tolist(), x[:, start:end],
                    selected[:, start:end] if selected is not None else None,
                )
            return out, counts
        industries = [None] * len(x)
    if selected is not None:
        x = np.where(selected == 1, x, np.nan)
    groups: dict[str, list[int]] = {}
    for i, industry in enumerate(industries):
        key = industry if spec.source == "industry" else "all"
        if key:
            groups.setdefault(key, []).append(i)
    out, counts = np.full(x.shape, np.nan), np.zeros(x.shape, dtype=np.uint16)
    for indices in groups.values():
        frame = pd.DataFrame(x[indices])
        size = frame.count().to_numpy()
        counts[indices] = size
        out[indices] = np.where(size >= spec.min_peers, spec.calculate(frame), np.nan)
    return out, counts


def evaluate_program(
    plan: Plan, values: dict[str, np.ndarray], industries: list[str | None] | np.ndarray, index: np.ndarray | None,
    *, active: np.ndarray | None = None,
) -> tuple[dict[str, np.ndarray], np.ndarray, dict[str, np.ndarray]]:
    """输入为股票 × 日期的数值矩阵。所有偏移只向前取历史数据。"""
    env = values.copy()
    counts: dict[str, np.ndarray] = {}
    valid = np.isfinite(env["close"])
    complete = valid.all()
    shape = valid.shape
    for name, vector in env.items():
        if np.isinf(vector).any() or (not complete and np.isfinite(vector[~valid]).any()):
            env[name] = np.where(valid & np.isfinite(vector), vector, np.nan)

    def evaluate(node: ast.expr) -> np.ndarray:
        if isinstance(node, ast.Name):
            return env[node.id]
        computed = compute(node)
        return np.where(valid & np.isfinite(computed), computed, np.nan)

    def compute(node: ast.expr) -> np.ndarray:
        if isinstance(node, ast.Constant):
            assert isinstance(node.value, (float, int))
            return np.broadcast_to(float(node.value), shape)
        if isinstance(node, ast.BinOp):
            return _BINARY[type(node.op)](evaluate(node.left), evaluate(node.right))
        if isinstance(node, ast.Compare):
            left = evaluate(node.left)
            result = np.ones(shape)
            for op, right_node in zip(node.ops, node.comparators, strict=True):
                right = evaluate(right_node)
                result = np.minimum(result, _compare(left, right, op))
                left = right
            return result
        if isinstance(node, ast.UnaryOp):
            val = evaluate(node.operand)
            if isinstance(node.op, ast.Not):
                return 1 - val
            return -val if isinstance(node.op, ast.USub) else val
        if isinstance(node, ast.BoolOp):
            combine = np.minimum if isinstance(node.op, ast.And) else np.maximum
            result = evaluate(node.values[0])
            for part in node.values[1:]:
                result = combine(result, evaluate(part))
            return result
        assert isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        spec = _FUNCTIONS[node.func.id]
        args = node.args[:-1] if spec.params.endswith("n") else node.args
        inputs = [evaluate(arg) for arg in args]
        if spec.source in {"scope", "industry"}:
            if active is not None:
                inputs[0] = np.where(active, inputs[0], np.nan)
            relative, sizes = _relative(spec, industries, *inputs)
            if active is not None:
                relative = np.where(active, relative, np.nan)
            counts[ast.unparse(node)] = sizes
            return relative
        if spec.source in {"index", "etf"}:
            assert index is not None
            inputs = [index]
        elif spec.source == "bars":
            inputs = [env["high"], env["low"], env["close"]]
        if spec.params.endswith("n"):
            window = node.args[-1]
            assert isinstance(window, ast.Constant) and isinstance(window.value, int)
            return spec.calculate(*inputs, window.value)
        return spec.calculate(*inputs)

    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        for name, rule in plan.rules.items():
            value = evaluate(rule.tree)
            env[name] = np.where(valid & np.isfinite(value), value, np.nan)
        matches = np.where(valid, evaluate(plan.event.tree), np.nan)
    if active is not None:
        matches[~active] = np.nan
        for name in plan.rules:
            env[name][~active] = np.nan
    return env, matches, counts
