"""把研究定义的首个错误定位到可修改的字段，供 CLI、MCP 和网页共用。"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from difflib import get_close_matches
from typing import Any, get_args

from pydantic import ValidationError

from kan.core.formulas import FUNCTIONS
from kan.domain.market_study import SECONDARY_PARAMETERS, WINDOW_FIELDS, StudyField

_FIELDS = get_args(StudyField)
_METRICS = '用 kan schema --section metrics --compact --format json 或 kan_schema(section="metrics", compact=true) 核对指标名及窗口。'
_FORMULA = '公式可使用 open、high、low、close、volume 或已声明的变量。用 MCP catalog="functions" 或 kan schema --section program --compact --format json 查函数。'
_CODES = "每个代码用六位数字字符串，保留前导零，去掉交易所后缀。"


def _alias(value: str) -> str:
    # 只保留短的公式标识符。自由文本、路径和疑似凭据不能成为返回路径的一部分。
    if (len(value) > 24 or not value.isidentifier() or value.startswith("_")
            or re.search(r"token|secret|password|api_?key|private|\d{6}", value, re.I)):
        return "*"
    return value


def _path(location: tuple[str | int, ...], kind: str) -> str:
    if location[:1] == ("body",):
        location = location[2:] if location[1:2] == ("program",) else location[1:]
    if location[:2] in (("frozen_scope", "members"), ("analysis", "breakdown")):
        return ".".join(map(str, location[:2]))
    if location[:3] in (("analysis", "segments", "groups"), ("analysis", "similar", "fields")):
        return ".".join(map(str, location[:3]))
    parts = list(map(str, location))
    # 未知属性的名字也来自请求，不能直接回显。
    if kind == "extra_forbidden" and parts and parts[-1] not in {"trace", "report", "view", "conditions", "windows"}:
        parts.pop()
    if len(parts) > 1 and parts[0] in {"metrics", "rules", "inputs", "market"}:
        parts[1] = _alias(parts[1])
    if len(parts) > 2 and parts[:2] == ["sweep", "axes"]:
        parts[2] = "*"
    if len(parts) > 2 and parts[0] == "inputs" and parts[2] in {"minute", "series", "chip", "finance", "valuation", "moneyflow", "period"}:
        del parts[2]  # Pydantic 判别联合中的 kind 不是路径层级。
    return ".".join(parts) or "program"


def _formula(message: str) -> tuple[str, str]:
    if message.startswith("未定义名称 "):
        name = message.removeprefix("未定义名称 ")
        if name in _FIELDS and name != "shape_distance":
            params = ',"window":5' if name in WINDOW_FIELDS else ""
            if name in SECONDARY_PARAMETERS:
                params += ',"secondary":2'
            return "指标要先声明才能用在公式中。", (
                f'例如 "metrics":{{"{name}":{{"field":"{name}"{params}}}}}，然后在公式中引用 {name}。'
            )
        if match := re.fullmatch(r"ma(\d{1,3})", name, flags=re.IGNORECASE | re.ASCII):
            n = int(match[1])
            if 2 <= n <= 360:
                return "均线变量要先声明。", f'例如 "metrics":{{"{name}":{{"field":"ma_close","window":{n}}}}}。'
        return "公式引用了未定义名称。", _FORMULA
    if message.startswith("未知函数 "):
        fn = message.removeprefix("未知函数 ").lower()
        if fn in ("ma", "sma"):
            return "公式不支持这个函数。", '算术平均用 mean(close, 5)。需要复权均线时可声明 "metrics":{"均线":{"field":"ma_close","window":5}}。'
        signature = next((s for s in FUNCTIONS if s.startswith(fn + "(")), None)
        return "公式包含未知函数。", f"请核对大小写和参数，使用 {signature}。" if signature else _FORMULA
    if message.startswith("循环引用 "):
        return "命名步骤存在循环引用。", "检查此步骤的依赖，移除对自身的直接或间接引用。"
    if message == "公式语法错误":
        return message, "检查括号。逻辑运算用小写 and、or、not，比较相等用 ==，例如 close > open and volume > 0。"
    if message in {"需要条件表达式", "需要数值表达式", "公式过长，请拆分为命名步骤",
                   "公式最多 1024 个字符", "嵌套公式最多回看 1080 个交易日",
                   "只允许指标、数字、算术、比较、逻辑及目录内的函数"}:
        return message, _FORMULA
    if message.removeprefix("请使用 ") in FUNCTIONS:
        return "函数参数有误。", message
    if "需要指定" in message and "benchmark" in message:
        return "指数或 ETF 函数需要对应的基准。", "指数例如 000300.SH，ETF 例如 ETF:510300.SH。"
    if "的窗口必须是" in message:
        return message, _FORMULA
    return "请检查公式的语法和参数。", _FORMULA


def _diagnose(issue: Mapping[str, Any]) -> tuple[str, str, str]:
    kind = issue["type"]
    path = _path(tuple(issue["loc"]), kind)
    value = issue.get("input")
    msg = str(issue["msg"]).removeprefix("Value error, ")
    if path == "frozen_scope.members":
        return path, "固定成员应为六位代码到 [简称, 行业或 null] 的映射。", "请从原始程序重新固定范围。"
    if kind == "value_error" and msg.startswith("「"):
        field = {"analysis": "analysis.explain", "analysis.audit.trace": "analysis.audit.trace.codes"}.get(path, "codes")
        return field, "股票代码格式不正确。", _CODES
    if kind in {"string_pattern_mismatch", "string_type"} and (
        path.endswith((".reference", ".symbol")) or re.search(r"(?:^|\.)codes\.\d+$", path)
    ):
        return path, "股票代码格式不正确。", _CODES
    if path == "event" and kind in {"missing", "string_too_short", "string_type"}:
        return path, "请填写事件条件 event。", "根据研究问题填写返回成立或不成立的公式，例如 close > open。"
    if kind == "extra_forbidden":
        if path in {"trace", "analysis.trace"}:
            return "analysis.audit.trace", "追溯设置放在条件贡献内。", "将 trace 移到 analysis.audit.trace，并用 analysis.audit.rules 指定布尔步骤。"
        if path == "windows":
            return "paths.windows", "观察窗口放在 paths 内。", '例如 "paths":{"windows":[1,3,5]}。'
        if path in {"report", "view"}:
            return path, "报告类型属于调用参数。", "MCP 把 view 放在 program 同层，CLI 使用 --report。"
        if path == "conditions":
            return path, "趋势筛选条件需要先转换。", "用 kan program - --from-trend screen 或 MCP kan_trend_program 转换。"
        return path, "此处包含不支持的字段。", "用 kan program --schema 查看可用字段和层级。"
    if path.startswith("metrics.") and kind == "literal_error":
        near = get_close_matches(value[:64], _FIELDS, n=1) if isinstance(value, str) else []
        hint = f"相近的指标名是 {near[0]}，请确认含义。" if near else ""
        return path, "指标名不在目录中。", hint + _METRICS
    if path.startswith("metrics.") and kind == "value_error":
        if isinstance(value, dict) and value.get("field") == "return_pct" and value.get("window") == 1:
            return path + ".window", "return_pct 至少需要两个交易日。", '查单日变化请改为 {"field":"change_pct"}，不传 window。'
        param = "secondary" if "第二参数" in msg or msg in SECONDARY_PARAMETERS.values() else "window"
        return path + "." + param, msg, _METRICS
    if kind in {"union_tag_invalid", "union_tag_not_found"}:
        return path + ".kind", "缺少有效的输入类型。", "请按来源指定 finance、valuation、moneyflow、chip、period、minute 或 series。"
    if path == "analysis.similar.window" and kind == "missing":
        return path, "相似案例需要走势窗口。", "window 取 2 至 120 的整数，表示比较几次连续收盘变化。"
    if path == "analysis.breakdown":
        return path, "分组设置无效。", "使用 industry、month、date 或含 metric 和严格递增 cuts 的对象。"
    if kind == "value_error":
        # 编译器会按依赖链返回 “步骤一 · 步骤二 · 问题”。只显示最接近错误的步骤。
        parts = msg.split(" · ")
        rules = value.get("rules") if isinstance(value, dict) else None
        if path == "program" and len(parts) > 1 and (parts[0] == "event" or (isinstance(rules, dict) and parts[0] in rules)):
            field = "event" if parts[-2] == "event" else "rules." + _alias(parts[-2])
            return field, *_formula(parts[-1])
        msg = parts[0]  # 去掉校验器附在末尾的任意名称。
        if msg.startswith("event 必须是条件表达式"):
            return "event", "事件公式需要返回成立或不成立。", "用比较表达式或命名布尔步骤，例如 close > open。"
        if "比较历史值" in msg and "compare_to" in msg:
            return "compare_to", msg, "移除 compare_to，改用 lag(close, 1) 等公式引用前一交易日。"
        if msg == "按后续结果查反例需指定 window":
            return "analysis.audit.trace.window", msg, "在 trace.window 里选一个 paths.windows 中的交易日数。"
        if msg in {"仅代码池接受代码列表", "请至少填写一个股票代码"}:
            return "codes", msg, '只查指定股票时传 "universe":"codes" 和 "codes" 数组。' + _CODES
        if msg.startswith("审查条件必须引用"):
            return "analysis.audit.rules", msg, '先声明 "rules":{"阳线":"close > open"}，再将步骤名放入 analysis.audit.rules 数组。'
        if "paths.windows" in msg:
            return "paths.windows", msg, '例如 "paths":{"windows":[1,3,5]}。追溯时 window 必须在其中。'
        if "关闭 analysis.only" in msg:
            return "analysis.only", msg, "设 analysis.only 为 false 后再校验。"
    if kind == "missing":
        msg = "缺少必填字段。"
    if kind == "json_invalid":
        return "program", "程序 JSON 语法错误。", "检查双引号、逗号和括号。"
    if path.startswith("analysis."):
        section = path.split(".")[1]
        if section in {"audit", "profiles", "factors", "similar", "segments"}:
            return path, msg, f'用 kan program --schema --report {section} 或 MCP catalog="{section}" 核对该项设置。'
    return path, msg, '核对字段后用 kan program - --check 或 MCP view="check" 校验。'


def program_feedback(exc: ValidationError | Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """CLI、MCP 和 Web 都用同一条修正提示。"""
    issues = exc.errors(include_context=False, include_url=False) if isinstance(exc, ValidationError) else exc
    first = issues[0]
    if isinstance(exc, ValidationError) and exc.title == "AuditTraceQuery":
        first = {**first, "loc": ("analysis", "audit", "trace", *first["loc"])}
    field, message, hint = _diagnose(first)
    return {"code": "invalid_program", "field": field, "message": message, "hint": hint}
