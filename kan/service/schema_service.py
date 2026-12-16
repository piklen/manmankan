"""Agent-facing schema discovery for manmankan."""
from __future__ import annotations

from typing import Any

from kan import __version__
from kan.core.find_registry import (
    DATA_DIMENSIONS,
    DIMENSION_DATA_FIELDS,
    DIMENSIONS_UNSUPPORTED_IN_ALL,
    FILTER_SPECS,
    FIND_FIELD_PRESETS,
    FIND_FIELD_SPECS,
    FIND_FILTER_HELP_GROUPS,
)
from kan.storage.export import FIND_SCHEMA_VERSION, HOLD_SCHEMA_VERSION, md_table

SCHEMA_DISCOVERY_VERSION = 1
VALID_SCHEMA_SECTIONS = ("all", "commands", "find", "metrics", "program", "mcp", "errors")


def build_schema_payload(*, section: str = "all", compact: bool = False) -> dict[str, Any]:
    """Build the machine-readable schema discovery payload."""
    normalized = section.strip().lower()
    if normalized not in VALID_SCHEMA_SECTIONS:
        valid = ", ".join(VALID_SCHEMA_SECTIONS)
        raise ValueError(f"不支持的 --section: {section} · 支持: {valid}")

    payload: dict[str, Any] = {
        "ok": True,
        "command": "schema",
        "schema_version": SCHEMA_DISCOVERY_VERSION,
        "package_version": __version__,
        "section": normalized,
        "compact": compact,
    }
    if normalized in ("all", "commands"):
        payload["commands"] = _command_schemas(compact=compact)
    if normalized in ("all", "find"):
        payload["find"] = _find_schema(compact=compact)
    if normalized in ("all", "metrics"):
        from kan.service.market_study import FIELD_CATALOG

        payload["metrics"] = {
            "show": "field[:window[:secondary]]",
            "where": "field[:window[:secondary]]:operator:value",
            "operators": ["gt", "gte", "lt", "lte", "eq"],
            "max_window": 360,
            "max_conditions": 32,
            "max_columns": 32,
            "fields": [
                {k: v for k, v in item.items() if not compact or k != "definition"}
                for item in FIELD_CATALOG
            ],
            "notes": [
                "字段的 window 为 true 时必填窗口，有 secondary 说明时必填第二参数。",
                "单组筛选中 columns 只展示，conditions 参与筛选。形态距离须使用单组和参照。",
                "有记录按交易日去重，缺资料为未知，零条记录不能证明没有相关交易。",
            ],
        }
    if normalized in ("all", "program"):
        from kan.service.programs import program_catalog

        catalog = program_catalog()
        if compact:
            catalog.pop("schema")
        payload["program"] = catalog
    if normalized in ("all", "mcp"):
        payload["mcp"] = _mcp_schema(compact=compact)
    if normalized in ("all", "errors"):
        payload["errors"] = _error_schema(compact=compact)
    return payload


def _command_schemas(*, compact: bool) -> list[dict[str, Any]]:
    commands: list[dict[str, Any]] = [
        {
            "name": "schema",
            "purpose": "Discover CLI JSON contracts, find DSL, MCP tools, and error envelopes.",
            "formats": ["terminal", "md", "json"],
            "success_keys": ["ok", "command", "schema_version", "package_version", "section"],
            "examples": [
                "kan schema --format json",
                "kan schema --format json --section find --compact",
            ],
        },
        {
            "name": "ai",
            "purpose": "查看研究入口、离线示例及本机命令。",
            "formats": ["terminal", "json"],
            "success_keys": ["command", "package_version", "example", "analysis", "tasks", "next"],
            "examples": ["kan ai --format json", "kan ai --commands --format json"],
            "notes": ["加 --commands 改为返回 commands 列表，json_option 表示是否支持 --format json。"],
        },
        {
            "name": "discover",
            "purpose": "Read local market breadth, industry differences and fixed-scope changes with coverage.",
            "formats": ["terminal", "json"],
            "success_keys": ["query", "as_of", "market", "industries", "members", "data_gaps"],
            "examples": ["kan discover --window 20 --format json"],
        },
        {
            "name": "observe",
            "purpose": "List, inspect or explicitly save observations and revisit their original members.",
            "formats": ["terminal", "json"],
            "success_keys": [],
            "examples": [
                "kan observe list --format json",
                "kan observe schema",
                "kan observe save request.json --format json",
                "kan observe review <id> --format json",
            ],
            "notes": [
                "list returns an array, show and save return the stored record, review returns observation, current, comparison and transitions.",
                "For an observed result, preserve the original query, as_of date and expected_fingerprint.",
            ],
        },
        {
            "name": "experiment",
            "purpose": "Compare explicit condition groups on one scope and date. Read a JSON file or - for stdin.",
            "formats": ["json"],
            "success_keys": ["as_of", "compared_at", "excluded_st", "variants"],
            "success_variants": {
                "full": {"required_keys": ["query", "scope_codes", "union_codes", "intersection_codes", "rows"]},
                "summary": {
                    "required_keys": ["scope_count", "union_count", "intersection_count"],
                    "variant_required_keys": ["matched_codes"],
                },
                "counts_only": {
                    "required_keys": ["scope_count", "union_count", "intersection_count"],
                    "variant_omitted_keys": ["matched_codes"],
                },
            },
            "examples": [
                "kan experiment request.json --counts-only",
                "kan experiment request.json --summary",
                "kan experiment --schema",
                "kan experiment - --format json",
                "kan experiment request.json --sync --counts-only",
                "kan experiment request.json --open",
            ],
            "notes": [
                "The default result is JSON. --summary returns matched_codes under each variant and omits individual evidence.",
                "For broad queries, --counts-only omits all code lists and takes precedence over --summary.",
                "--sync explicitly fills the missing dates and metrics needed by the groups before running.",
                "--open loads the validated request into a local Web session for editing without running it.",
            ],
        },
        {
            "name": "follow",
            "purpose": "固定已有结果的日期和名单，观察原股票后续变化，保留行情缺口。",
            "formats": ["json"],
            "success_keys": ["event_date", "as_of", "windows", "coverage", "summaries", "warnings"],
            "examples": ["kan follow result.json --windows 1,5,20 --summary",
                         "kan follow - --benchmark 000300.SH --counts-only",
                         "kan follow result.json --from-day 2026-05-07 --from-change entered --summary",
                         "kan follow result.json --from-group 观察组 --benchmark ETF:510300.SH --summary"],
            "notes": ["输入为 trend、program 或 experiment 的完整 JSON 或摘要。用 --from-group 选择对照组，experiment 必填。--as-of 不改变事件日。",
                      "另选日期用 --from-day，需要开启 analysis.timeline 的完整程序结果。--from-change 可选 matched、entered、continued、exited。"],
        },
        {
            "name": "replay",
            "purpose": "从已有完整研究结果提取单项报告、研究程序或用本机资料复算。",
            "formats": ["json"],
            "success_keys": ["as_of", "coverage", "program_sha256", "result_sha256"],
            "examples": ["kan replay run.json --verify", "kan replay run.json --report trace", "kan replay run.json --program",
                         "kan replay run.json --page codes --limit 5", "kan replay run.json --to-web"],
            "notes": ["默认只读文件，只有 --verify 会读取本机行情。"],
        },
        {
            "name": "cohorts",
            "purpose": "按原日期比较原池和独立分组，允许重叠，逐批核对后续表现与证据。",
            "formats": ["json"],
            "success_keys": ["as_of", "coverage", "pool", "groups", "overlaps", "warnings"],
            "examples": ["kan cohorts --schema", "kan cohorts batches.json --counts-only", "kan cohorts - --summary"],
            "notes": ["各批必须提供原始名单。同日等权、跨日汇总和逐股统计分开。"],
        },
        {
            "name": "dossier",
            "purpose": "按披露日期核对连续季度财务和自带事件。",
            "formats": ["json"],
            "success_keys": ["ok", "as_of", "subjects", "notes"],
            "examples": ["kan dossier 000001 --as-of 2026-05-08 --quarters 4 --view latest"],
            "notes": ["默认只读。--fields none 可仅处理 --events 传入的结构化事件。"],
        },
        {
            "name": "program",
            "purpose": "组合研究条件，检验条件贡献、走势与同行、因子与相似案例，支持历史范围、财报、分钟和成交模拟。",
            "formats": ["json"],
            "success_keys": ["as_of", "first_date", "coverage", "summaries", "warnings"],
            "examples": ["kan program --examples", "kan program --example pullback --event 'then(breakout, pullback, 5)' | kan program - --check",
                         "kan program study.json --brief --save-run run.json", "kan program study.json --to-web",
                         "kan program study.json --counts-only", "kan program study.json --summary",
                         "kan program study.json --plan", "kan program study.json --freeze-scope > fixed.json",
                         "kan program study.json --events-jsonl events.jsonl --summary",
                         "kan program query.json --from-trend audit --lookback 20 --windows 3,5 > audit.json",
                         "kan program audit.json --report audit"],
            "notes": ["kan schema --section program --format json", "完整结果和摘要都包含截止日 matched_codes。开启 analysis.timeline 后仅完整结果保留逐日分组代码。"],
        },
        {
            "name": "trend",
            "purpose": "Filter daily trends by explicit conditions and boards. Display extra metrics without filtering, or recheck only previously matched codes.",
            "formats": ["terminal", "json"],
            "success_keys": ["as_of", "coverage", "condition_coverage", "common_data_date", "common_data_count", "comparison", "warnings"],
            "success_variants": {
                "full": {"required_keys": ["query", "rows", "missing_rows", "scope_codes"]},
                "summary": {"required_keys": ["query", "rows", "matched_codes", "missing_reasons", "column_missing", "column_coverage"]},
                "counts_only": {"required_keys": ["missing_reasons", "column_missing", "column_coverage"]},
            },
            "examples": [
                "kan trend --universe all --board main,chinext --up-days 2 --show turnover_rate --counts-only",
                "kan trend --universe all --board main,chinext --up-days 2 --show turnover_rate --summary",
                "kan trend --from-result result.json --where market_cap_yi:gt:100 --show turnover_sum_pct:5 --summary",
                "kan trend --codes 000001 --show ma_spread_pct:5:20,positive_segments:5:4 --summary",
                "kan trend --universe all --where min_segment_return_pct:20:gt:0 --format json",
                "kan trend --codes 600519 --where return_pct:20:gt:0 --where return_pct:60:gt:0 --sync",
                "kan trend --universe all --down-days 5 --compare-to previous_session --format json",
            ],
            "notes": [
                "Use kan schema --section metrics --format json for field names, units, windows and secondary parameters.",
                "--show adds display columns and keeps nulls. Only --where or other conditions filter rows.",
                "Repeat --industry or use comma-separated names. Summary and counts_only report column_coverage among matches. Zero is an available value.",
                "condition_coverage counts each metric once across the entire scope before filtering. If evaluated is zero, check missing data before interpreting zero matches.",
                "--up-days 2 --comparison lte means 1–2 days. --where up_days:lte:2 and MCP conditions include zero.",
                "--from-result reads a full or summary trend JSON file (or - for stdin). Reuses matched codes only, not filters or dates.",
                "--counts-only takes precedence over --summary, omits query, rows and all code lists, and cannot be used with --from-result as input.",
                "--summary emits JSON without sparklines. Recheck via MCP with universe=codes and codes from matched_codes.",
                "Only --sync explicitly fills missing data.",
            ],
        },
        {
            "name": "study",
            "purpose": "Run explicit daily conditions across current matches and historical events; inspect full denominators and frozen evidence.",
            "formats": ["terminal", "json"],
            "success_keys": ["study_id", "run_id", "query", "as_of", "coverage", "distribution", "current_matches", "events", "events_total", "diff"],
            "examples": ["kan study schema", "kan study catalog", "kan study run query.json --format json", "kan study list --format json"],
        },
        {
            "name": "ohlc",
            "purpose": "Evaluate explicit joint candle/close and recent range-low rules with a fixed adjustment basis.",
            "formats": ["json"],
            "schema_version": 1,
            "success_keys": ["ok", "command", "request", "as_of", "adjustment", "sources", "coverage", "rows", "evaluated_rows", "excluded"],
            "examples": ["kan ohlc --help"],
        },
        {
            "name": "research",
            "purpose": "Build an evidence bundle with per-dimension dates, sources, units and explicit gaps.",
            "formats": ["terminal", "json"],
            "schema_version": 1,
            "success_keys": ["ok", "command", "bundle_id", "request", "status", "subjects", "evidence", "coverage", "errors"],
            "examples": ["kan research 600519 --format json", "kan research 600519 --dimensions income,balancesheet,cashflow --refresh --format json"],
        },
        {
            "name": "examples",
            "purpose": "Show copyable end-to-end workflows.",
            "formats": ["terminal", "md", "json"],
            "success_keys": ["command", "examples"],
            "examples": ["kan examples --format json"],
        },
        {
            "name": "guide",
            "purpose": "Show copyable commands by user intent.",
            "formats": ["terminal"],
            "success_keys": [],
            "examples": ["kan guide --topic holdings"],
        },
        {
            "name": "daily",
            "purpose": "Summarize the default pool with factual daily context.",
            "formats": ["terminal", "md", "json"],
            "schema_version": "0.1",
            "success_keys": ["ok", "schema_version", "command", "pool", "facts"],
            "examples": ["kan daily --format json"],
        },
        {
            "name": "fields list",
            "purpose": "List kan find JSON field presets and exact field whitelist.",
            "formats": ["terminal", "md", "json"],
            "success_keys": ["command", "presets", "fields"],
            "examples": ["kan fields list --format json"],
        },
        {
            "name": "find",
            "purpose": "Run objective A-share stock filters and emit AI-consumable matches.",
            "formats": ["terminal", "md", "json"],
            "schema_version": FIND_SCHEMA_VERSION,
            "success_keys": [
                "ok", "schema_version", "command", "result_schema", "rule",
                "results", "data_availability", "stats",
            ],
            "examples": [
                "kan find --codes 600519,000858 --format json --dry-run",
                "kan find --codes 600519,000858 --fields @core,@valuation,@moneyflow,@technical --format json",
                "kan find --all --pe lt:20 --fields @core,@valuation --format json",
            ],
        },
        {
            "name": "scan",
            "purpose": "Scan watchlist/code pool/industry/theme positions across periods.",
            "formats": ["terminal", "md", "json"],
            "success_keys": [
                "ok", "schema_version", "command", "query_time", "stats", "results",
            ],
            "examples": ["kan scan --codes 600519,000858 --periods 5,20,60 --format json"],
        },
        {
            "name": "info",
            "purpose": "Return one stock's position, valuation, moneyflow, and limit facts.",
            "formats": ["terminal", "md", "json"],
            "success_keys": ["ok", "schema_version", "command", "query_time", "stats", "result"],
            "examples": ["kan info 600519 --format json"],
        },
        {
            "name": "range",
            "purpose": "Return one or up to 20 stocks' historical intraday ranges and close outcomes after threshold touches.",
            "formats": ["terminal", "json"],
            "success_keys": [
                "ok", "schema_version", "command", "query_time", "stats", "disclaimer",
            ],
            "success_variants": {
                "single": {
                    "required_keys": [
                        "ok", "schema_version", "command", "query_time", "stats",
                        "disclaimer", "study",
                    ],
                },
                "batch": {
                    "required_keys": [
                        "ok", "schema_version", "command", "query_time", "stats",
                        "disclaimer", "studies", "errors", "partial",
                    ],
                    "error_required_when": "errors is non-empty",
                },
            },
            "examples": [
                "kan range 600519 --format json",
                "kan range --codes 600519,000858 --format json",
                "kan range 600519 --down 3 --up 7 --format json",
            ],
            "notes": [
                "Single-stock JSON uses study; --codes JSON uses studies/errors/partial.",
                "Batch responses include top-level error whenever per-stock errors is non-empty.",
                (
                    "threshold_pct is the 4-decimal classification value; "
                    "reference_price is a 0.01 CNY ROUND_HALF_UP projection."
                ),
            ],
        },
        {
            "name": "history",
            "purpose": "Return local scan snapshot history for one stock.",
            "formats": ["terminal", "md", "json"],
            "success_keys": ["ok", "schema_version", "command", "query_time", "stats", "series"],
            "examples": ["kan history 600519 --period 60 --format json"],
        },
        {
            "name": "board rank",
            "purpose": "Return objective board-level moneyflow, gain, or position rows.",
            "formats": ["terminal", "md", "json", "csv"],
            "success_keys": ["ok", "schema_version", "command", "query_time", "stats", "results"],
            "examples": ["kan board rank --kind industry --by moneyflow --format json"],
        },
        {
            "name": "board trend",
            "purpose": "Treat industry or concept indexes as OHLC series and return objective streak rows.",
            "formats": ["terminal", "md", "json", "csv"],
            "success_keys": [
                "ok", "schema_version", "command", "query_time", "kind", "mode",
                "filters", "data_cutoff", "stats", "data_availability", "results",
            ],
            "examples": [
                "kan board trend --kind industry --up 3 --format json",
                "kan board trend --kind theme --up 3 --candle --format json",
            ],
        },
        {
            "name": "hold",
            "purpose": "Query or maintain local holdings facts; supports masking private values.",
            "formats": ["terminal", "md", "json"],
            "schema_version": HOLD_SCHEMA_VERSION,
            "success_keys": ["ok", "command", "schema_version", "masked", "results", "account"],
            "examples": ["kan hold --format json --mask"],
        },
        {
            "name": "index",
            "purpose": "Return common A-share index_daily position rows.",
            "formats": ["terminal", "md", "json"],
            "success_keys": ["ok", "schema_version", "command", "query_time", "period", "results"],
            "examples": ["kan index sh --period 60 --format json"],
        },
        {
            "name": "mcp install",
            "purpose": "Preview or register the local MCP server in user-level AI client configs.",
            "formats": ["terminal", "md", "json"],
            "success_keys": [
                "ok", "command", "dry_run", "selected_clients", "server", "results", "summary",
            ],
            "examples": [
                "kan mcp install --dry-run --format json",
                "kan mcp install --client codex --dry-run --format json",
            ],
        },
    ]
    if not compact:
        return commands
    return [
        {
            "name": item["name"],
            "formats": item["formats"],
            "schema_version": item.get("schema_version"),
            "example": item["examples"][0],
        }
        for item in commands
    ]


def _find_schema(*, compact: bool) -> dict[str, Any]:
    filters = [
        {
            "name": name,
            "flag": spec.flag,
            "dimension": spec.dimension,
            "supports_all": spec.supports_all,
            **({} if compact else {
                "source": spec.source,
                "frequency": spec.frequency,
                "missing_semantics": spec.missing_semantics,
            }),
        }
        for name, spec in FILTER_SPECS.items()
    ]
    fields = [
        {
            "path": path,
            "dimension": spec.dimension,
            **({} if compact else {
                "needs_kline": spec.needs_kline,
                "needs_valuation_context": spec.needs_valuation_context,
            }),
        }
        for path, spec in FIND_FIELD_SPECS.items()
    ]
    dimensions = [
        {
            "name": name,
            "supports_all": name not in DIMENSIONS_UNSUPPORTED_IN_ALL,
            **({} if compact else {"availability_fields": list(DIMENSION_DATA_FIELDS[name])}),
        }
        for name in DATA_DIMENSIONS
    ]
    return {
        "schema_version": FIND_SCHEMA_VERSION,
        "condition_syntax": {
            "numeric": "<operator>:<value>, e.g. lt:20 or gt:1000",
            "windowed": "<window>:<operator>:<value>, e.g. 180:lt:30",
            "streak": "<direction>:<operator>:<days>, e.g. up:gte:2",
            "match_mode": "--any makes filters OR; default is AND",
        },
        "data_dimensions": dimensions,
        "filter_groups": [
            {
                "key": group.key,
                "title": group.title,
                "filters": list(group.filters),
                **({} if compact else {"note": group.note}),
            }
            for group in FIND_FILTER_HELP_GROUPS
        ],
        "filters": filters,
        "field_presets": {k: list(v) for k, v in FIND_FIELD_PRESETS.items()},
        "fields": fields,
        "result_schemas": ["full", "compact", "fields", "agent_summary", "delta"],
        "agent_options": {
            "dry_run": "--dry-run / --explain returns mode=query_plan without fetching data",
            "agent_summary": "--agent-summary returns field coverage, missing counts, distributions, and samples",
            "snapshot_delta": "--snapshot returns snapshot.id; --since <id> returns snapshot_delta",
        },
    }


def _mcp_schema(*, compact: bool) -> dict[str, Any]:
    from kan.mcp.server import PROTOCOL_VERSION, SERVER_NAME, SERVER_VERSION, TOOLS

    tools: list[dict[str, Any]] = []
    for spec in TOOLS.values():
        schema = spec.input_schema
        if compact:
            input_schema: dict[str, Any] = {
                "properties": sorted((schema.get("properties") or {}).keys()),
            }
            if schema.get("required"):
                input_schema["required"] = schema["required"]
        else:
            input_schema = schema
        output_schema = spec.output_schema or {"type": "object", "additionalProperties": True}
        tools.append({
            "name": spec.name,
            "description": spec.description,
            "inputSchema": input_schema,
            "outputSchema": (
                {"type": output_schema.get("type", "object")}
                if compact else output_schema
            ),
        })
    return {
        "server": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "protocol_version": PROTOCOL_VERSION,
        "tools": tools,
    }


def _error_schema(*, compact: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "json_error_envelope": {
            "ok": False,
            "command": "<command>",
            "error": {
                "code": "<machine_code>",
                "reason": "<machine_code>",
                "message": "<human_readable_message>",
                "hint": "<optional_next_step>",
                "next_command": "<optional_copyable_command>",
            },
            "disclaimer": "<present for stock-data commands>",
        },
        "exit_codes": [
            {"code": 0, "meaning": "success"},
            {"code": 1, "meaning": "runtime/data/config failure"},
            {"code": 2, "meaning": "invalid user input"},
        ],
    }
    if not compact:
        payload["notes"] = [
            "Prefer --format json for agent workflows.",
            "Treat missing metrics as data semantics, not investment advice.",
            "Read data_availability before interpreting empty find results.",
        ]
    return payload


def _metric_rows(metrics: dict[str, Any]) -> list[list[str]]:
    return [
        [item["field"], item["label"], item["unit"] or "—",
         f'{item["min_window"]}–{metrics["max_window"]} 日' if item["window"] else "—",
         item.get("secondary", "—")]
        for item in metrics["fields"]
    ]


def render_schema_markdown(payload: dict[str, Any]) -> str:
    """Render schema discovery as compact markdown."""
    lines = [
        "# manmankan Agent Schema",
        "",
        f"- schema_version: `{payload['schema_version']}`",
        f"- package_version: `{payload['package_version']}`",
        f"- section: `{payload['section']}`",
        "",
    ]
    if commands := payload.get("commands"):
        rows = [
            [
                f"`{item['name']}`",
                ", ".join(f"`{fmt}`" for fmt in item["formats"]),
                f"`{item.get('example') or item['examples'][0]}`",
            ]
            for item in commands
        ]
        lines.extend(["## Commands", "", md_table(["command", "formats", "example"], rows), ""])
    if find := payload.get("find"):
        lines.extend([
            "## Find",
            "",
            f"- find_schema_version: `{find['schema_version']}`",
            f"- filters: `{len(find['filters'])}`",
            f"- fields: `{len(find['fields'])}`",
            f"- presets: {', '.join(f'`{k}`' for k in find['field_presets'])}",
            "",
        ])
    if metrics := payload.get("metrics"):
        lines.extend(["## 日线指标", "", md_table(
            ["字段", "名称", "单位", "窗口", "第二参数"], _metric_rows(metrics),
        ), ""])
    if program := payload.get("program"):
        lines.extend(["## 研究程序", "", md_table(["函数", "含义"], [
            [name, meaning] for name, meaning in program["functions"].items()
        ]), ""])
    if mcp := payload.get("mcp"):
        rows = [
            [f"`{tool['name']}`", str(tool["description"])]
            for tool in mcp["tools"]
        ]
        lines.extend(["## MCP Tools", "", md_table(["tool", "description"], rows), ""])
    if payload.get("errors"):
        lines.extend([
            "## Errors",
            "",
            "JSON mode uses `ok:false` with `error.code`, `error.message`, and optional `error.hint`.",
            "",
        ])
    return "\n".join(lines).rstrip() + "\n"


def render_schema_terminal(payload: dict[str, Any]) -> str:
    """Render schema discovery as plain terminal text."""
    lines = [
        "慢慢看 · Agent Schema",
        f"schema_version: {payload['schema_version']}",
        f"package_version: {payload['package_version']}",
        f"section: {payload['section']}",
        "",
    ]
    if commands := payload.get("commands"):
        lines.append("Commands:")
        for item in commands:
            example = item.get("example") or item["examples"][0]
            lines.append(f"  - {item['name']}: {example}")
        lines.append("")
    if find := payload.get("find"):
        lines.extend([
            "Find:",
            f"  schema_version: {find['schema_version']}",
            f"  filters: {len(find['filters'])}",
            f"  fields: {len(find['fields'])}",
            f"  presets: {', '.join(find['field_presets'])}",
            "",
        ])
    if metrics := payload.get("metrics"):
        lines.append("字段 · 名称 · 单位 · 窗口 · 第二参数")
        lines.extend("  " + " · ".join(row) for row in _metric_rows(metrics))
        lines.append("")
    if program := payload.get("program"):
        lines.append("研究程序 · kan program --examples")
        lines.extend(f"  {name} · {meaning}" for name, meaning in program["functions"].items())
        lines.append("")
    if mcp := payload.get("mcp"):
        lines.append("MCP tools:")
        for tool in mcp["tools"]:
            lines.append(f"  - {tool['name']}")
        lines.append("")
    if payload.get("errors"):
        lines.extend([
            "Errors:",
            "  JSON failures use ok:false + error.code/message/hint.",
            "",
        ])
    lines.append("Agent tip: use `kan schema --format json --section find --compact` for low-context discovery.")
    return "\n".join(lines)
