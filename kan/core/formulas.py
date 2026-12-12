"""研究表达式。只解释已校验的算子，数值和条件都用 NaN 表示未知。"""
from __future__ import annotations

import ast
import keyword
import math
import operator
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from kan.core.returns import rolling_returns

BARS = {"open", "high", "low", "close", "volume"}
FUNCTIONS = {
    "lag(x,n)": "n 个交易日前的数值或条件",
    "count(b,n)": "含今天的最近 n 日成立次数",
    "every(b,n)": "最近 n 日是否每天成立",
    "any_of(b,n)": "最近 n 日是否有一天成立",
    "since(b,n)": "最近 n 日内最后一次成立距今天数，今天为 0，没有则未知",
    "then(a,b,n)": "今天 b 成立且此前 n 日内 a 成立过，不含今天",
    "cross_above(x,y)": "昨日 x ≤ y 且今天 x > y",
    "cross_below(x,y)": "昨日 x ≥ y 且今天 x < y",
    "mean(x,n)": "最近 n 日算术平均",
    "lowest(x,n)": "最近 n 日最低值",
    "highest(x,n)": "最近 n 日最高值",
    "abs(x)": "绝对值",
    "scope_excess(x)": "相对当日范围内中位数的差值",
    "industry_excess(x)": "相对当日范围内同行业中位数的差值",
    "scope_percentile(x)": "当日范围内百分位，0–100，并列取平均秩",
    "industry_percentile(x)": "当日范围内同行业百分位，0–100，并列取平均秩",
    "index_return(n)": "benchmark 指数 n 日收盘涨跌幅（%）",
}
_NAMES = {s.split("(")[0] for s in FUNCTIONS}
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_COMPARE = {ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le,
            ast.Eq: operator.eq, ast.NotEq: operator.ne}
_CROSS = {"cross_above", "cross_below"}
_PEERS = {s for s in _NAMES if s.startswith(("scope_", "industry_"))}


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


def compile_program(metrics: Iterable[str], rules: dict[str, str], event: str, benchmark: str | None) -> Plan:
    """按依赖解析命名公式，拒绝循环、非字面量窗口、未来引用与类型混用。"""
    types = dict.fromkeys(BARS, (False, 0))
    compiled: dict[str, Formula] = {}
    active: set[str] = set()
    calls: set[str] = set()
    peers: set[str] = set()
    for name in [*metrics, *rules]:
        if (not name.isidentifier() or keyword.iskeyword(name) or name.startswith("_") or len(name) > 64
                or unicodedata.normalize("NFKC", name) != name or name in types or name in _NAMES):
            raise ValueError(f"名称无效、保留或重复 · {name[:64]}")
        types[name] = (False, 0)

    def parse(label: str, source: str) -> Formula:
        if len(source) > 1024:
            raise ValueError(f"{label} · 公式最多 1024 个字符")
        try:
            node = ast.parse(source.strip(), mode="eval").body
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
        if fn not in _NAMES:
            raise ValueError(f"未知函数 {fn}")
        calls.add(fn)
        signature = next(s for s in FUNCTIONS if s.startswith(fn + "("))
        if len(args) != signature.count(",") + 1:
            raise ValueError(f"请使用 {signature}")
        if fn in _PEERS:
            peers.add(ast.unparse(node))
            if len(peers) > 16:
                raise ValueError("每个程序最多使用 16 种横截面对照，请拆分研究范围或复用命名步骤")
        if fn in _PEERS or fn == "abs":
            return False, require(args[0], False)
        if fn in _CROSS:
            return True, 1 + max(require(x, False) for x in args)
        size = args[-1]
        if not isinstance(size, ast.Constant) or type(size.value) is not int or not 1 <= size.value <= 360:
            raise ValueError(f"{fn} 的窗口必须是 1–360 的整数常量")
        n = int(size.value)
        if fn == "index_return":
            if not benchmark:
                raise ValueError("index_return 需要指定 benchmark 指数代码")
            return False, n
        if fn == "lag":
            kind, depth = infer(args[0])
            return kind, depth + n
        if fn == "then":
            return True, max(require(args[0], True) + n, require(args[1], True))
        depth = require(args[0], fn in {"since", "count", "every", "any_of"})
        return fn in {"every", "any_of"}, depth + n - 1

    for name in rules:
        resolve(name)
    trigger = parse("event", event)
    if not trigger.boolean:
        raise ValueError("event 必须是条件表达式，例如 close > open")
    history = max([trigger.history, *(f.history for f in compiled.values())])
    return Plan(compiled, trigger, history, "index_return" in calls, any(s.startswith("industry_") for s in calls))


def _shift(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(x.shape, np.nan)
    out[:, n:] = x[:, :-n]
    return out


def _rolling(x: np.ndarray, n: int, fn: str) -> np.ndarray:
    # 每行一只股票。窗口必须连续完整，未知不折算成零。
    roll = pd.DataFrame(x.T).rolling(n)
    if fn == "mean":
        return roll.mean().to_numpy().T
    if fn in {"every", "lowest"}:
        return roll.min().to_numpy().T
    if fn in {"any_of", "highest"}:
        return roll.max().to_numpy().T
    if fn == "since":
        days = np.arange(x.shape[1])
        marked = np.where(x == 1, days, np.where(x == 0, -1, np.nan))
        last = pd.DataFrame(marked.T).rolling(n).max().to_numpy().T
        return np.where(last >= 0, days - last, np.nan)
    return roll.sum().to_numpy().T


def _compare(x: np.ndarray, y: np.ndarray, op: ast.cmpop) -> np.ndarray:
    return np.where(np.isfinite(x) & np.isfinite(y), _COMPARE[type(op)](x, y), np.nan)


def _relative(x: np.ndarray, industries: list[str | None], fn: str) -> tuple[np.ndarray, np.ndarray]:
    groups: dict[str, list[int]] = {}
    for i, industry in enumerate(industries):
        key = industry if fn.startswith("industry_") else "all"
        if key:
            groups.setdefault(key, []).append(i)
    out, counts = np.full(x.shape, np.nan), np.zeros(x.shape, dtype=np.uint16)
    for indices in groups.values():
        frame = pd.DataFrame(x[indices])
        size = frame.count().to_numpy()
        counts[indices] = size
        if fn.endswith("_excess"):
            values = frame - frame.median()
        else:
            values = (frame.rank(method="average") - 1) * 100 / np.maximum(1, size - 1)
        out[indices] = np.where(size >= 2, values.to_numpy(), np.nan)
    return out, counts


def evaluate_program(
    plan: Plan, values: dict[str, np.ndarray], industries: list[str | None], index: np.ndarray | None,
) -> tuple[dict[str, np.ndarray], np.ndarray, dict[str, np.ndarray]]:
    """输入为股票 × 日期的数值矩阵。所有偏移只向前取历史数据。"""
    env = values.copy()
    counts: dict[str, np.ndarray] = {}
    valid = np.isfinite(env["close"])
    shape = valid.shape
    if not valid.all():
        for name, vector in env.items():
            if np.isfinite(vector[~valid]).any():
                env[name] = np.where(valid, vector, np.nan)

    def evaluate(node: ast.expr) -> np.ndarray:
        if isinstance(node, ast.Name):
            return env[node.id]
        return np.where(valid, compute(node), np.nan)

    def compute(node: ast.expr) -> np.ndarray:
        if isinstance(node, ast.Constant):
            assert isinstance(node.value, (float, int))
            return np.broadcast_to(float(node.value), shape)
        if isinstance(node, ast.BinOp):
            val = _BINARY[type(node.op)](evaluate(node.left), evaluate(node.right))
            return np.where(np.isfinite(val), val, np.nan)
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
        fn, args = node.func.id, node.args
        if fn == "index_return":
            assert index is not None and isinstance(args[0], ast.Constant)
            assert isinstance(args[0].value, int)
            n = args[0].value
            # 与个股区间涨跌共用口径，避免相同价格路径因浮点运算顺序不同而误报上穿。
            return np.broadcast_to(rolling_returns(index, np.isfinite(index), n), shape)
        x = evaluate(args[0])
        if fn in _PEERS:
            relative, sizes = _relative(np.where(valid, x, np.nan), industries, fn)
            counts[ast.unparse(node)] = sizes
            return relative
        if fn == "abs":
            return np.abs(x)
        if fn in _CROSS:
            y = evaluate(args[1])
            if fn == "cross_below":
                x, y = y, x
            return np.minimum(_shift(_compare(x, y, ast.LtE()), 1), _compare(x, y, ast.Gt()))
        assert isinstance(args[-1], ast.Constant)
        assert isinstance(args[-1].value, int)
        n = args[-1].value
        if fn == "lag":
            return _shift(x, n)
        if fn == "then":
            return np.minimum(_shift(_rolling(x, n, "any_of"), 1), evaluate(args[1]))
        return _rolling(x, n, fn)

    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        for name, rule in plan.rules.items():
            value = evaluate(rule.tree)
            env[name] = np.where(valid & np.isfinite(value), value, np.nan)
        matches = np.where(valid, evaluate(plan.event.tree), np.nan)
    return env, matches, counts
