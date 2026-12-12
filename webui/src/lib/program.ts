import type { ResearchProgram } from "../api/client";
import { screenDraftToQuery, screenInputError, screenQueryToDraft, type ColumnDraft } from "./screener";
import { conditionLabel, FIELDS, swingInputError, windowDraft, windowError, windowValues } from "./study";

export function programDraft(program: ResearchProgram) {
  const { universe, codes, boards, industries, exclude_st, as_of } = program;
  return {
    title: program.title,
    scope: screenQueryToDraft({
      universe,
      codes,
      boards,
      industries,
      exclude_st: Boolean(exclude_st),
      as_of,
      swing_reversal_pct: program.swing_reversal_pct,
    }),
    lookback: String(program.lookback_days),
    policy: program.sample_policy,
    limit: String(program.detail_limit ?? 200),
    benchmark: program.benchmark ?? "",
    metrics: Object.entries(program.metrics ?? {}).map(([name, metric]) => ({
      name,
      field: metric.field,
      ...windowDraft(metric),
    })),
    rules: Object.entries(program.rules ?? {}).map(([name, expression]) => ({ name, expression })),
    event: program.event,
    windows: program.paths?.windows.join(", ") ?? "",
    rise: String(program.paths?.rise_pct ?? ""),
    fall: String(program.paths?.fall_pct ?? ""),
    drawdown: String(program.paths?.drawdown_pct ?? ""),
  };
}
export type ProgramDraft = ReturnType<typeof programDraft>;

function pathWindows(value: string) {
  return [
    ...new Set(
      value
        .split(/[\s,，、;；]+/)
        .filter(Boolean)
        .map(Number),
    ),
  ];
}

export function programError(draft: ProgramDraft) {
  const scopeError = screenInputError(draft.scope);
  if (scopeError) return scopeError;
  const swingError = swingInputError(draft.metrics, draft.scope.swingReversal);
  if (swingError) return swingError;
  if (!draft.title.trim()) return "请填写程序名称。";
  const between = (value: number, min: number, max: number) =>
    Number.isInteger(value) && value >= min && value <= max;
  if (!between(Number(draft.lookback), 1, 252)) return "历史范围请填写 1–252 个交易日。";
  if (!between(Number(draft.limit), 1, 5000)) return "事件明细条数请填写 1–5000 之间的整数。";
  const windows = pathWindows(draft.windows);
  if (!windows.length && draft.policy === "non_overlapping") return "采用不重叠取样时需要填写后续窗口。";
  if (
    draft.windows.trim() &&
    (!windows.length || windows.length > 8 || windows.some((value) => !between(value, 1, 120)))
  )
    return "后续窗口最多 8 个，分别填写 1–120 个交易日。";
  if (!windows.length && (draft.rise || draft.fall || draft.drawdown))
    return "请添加后续窗口，或清空路径阈值。";
  if (
    [draft.rise, draft.fall, draft.drawdown].some((value) => value && !(Number(value) > 0)) ||
    Number(draft.drawdown) >= 100 ||
    Number(draft.fall) >= 100
  )
    return "路径阈值用正数，回撤和下跌幅度均应小于 100%。";
  const names = [...draft.metrics, ...draft.rules].map((item) => item.name.trim());
  if (names.some((name) => !name)) return "请给每个指标和计算步骤命名。";
  if (new Set(names).size !== names.length) return "指标和计算步骤的名称不能重复。";
  for (const metric of draft.metrics) {
    const issue = windowError(metric.field, metric);
    if (issue) return `${metric.name} · ${issue}`;
  }
  if (draft.rules.some((rule) => !rule.expression.trim())) return "请填写每个计算步骤的公式。";
  if (!draft.event.trim()) return "请填写事件条件。";
  return null;
}

export function compileProgram(draft: ProgramDraft): ResearchProgram {
  const { universe, codes, boards, industries, exclude_st, as_of } = screenDraftToQuery(draft.scope);
  const windows = pathWindows(draft.windows);
  return {
    title: draft.title.trim(),
    universe,
    codes,
    boards,
    industries,
    exclude_st,
    as_of,
    swing_reversal_pct: Number(draft.scope.swingReversal),
    lookback_days: Number(draft.lookback),
    sample_policy: draft.policy,
    detail_limit: Number(draft.limit),
    benchmark: draft.benchmark.trim() || null,
    metrics: Object.fromEntries(
      draft.metrics.map((metric) => [metric.name.trim(), windowValues(metric.field, metric)]),
    ),
    rules: Object.fromEntries(
      draft.rules.map(({ name, expression }) => [name.trim(), expression.trim()]),
    ),
    event: draft.event.trim(),
    paths: windows.length
      ? {
          windows,
          rise_pct: draft.rise ? Number(draft.rise) : null,
          fall_pct: draft.fall ? Number(draft.fall) : null,
          drawdown_pct: draft.drawdown ? Number(draft.drawdown) : null,
        }
      : null,
  };
}

export function metricTitle(metric: ColumnDraft) {
  return windowError(metric.field, metric)
    ? FIELDS[metric.field].label
    : conditionLabel(windowValues(metric.field, metric));
}

const operators = new Map(
  Object.entries({
    open: "开盘价",
    high: "最高价",
    low: "最低价",
    close: "收盘价",
    volume: "成交量",
    and: "且",
    or: "或",
    not: "非",
    lag: "回溯",
    count: "满足天数",
    every: "每天满足",
    any_of: "至少一次",
    since: "距上次",
    then: "先后出现",
    cross_above: "上穿",
    cross_below: "下穿",
    mean: "平均",
    lowest: "最低",
    highest: "最高",
    abs: "绝对值",
    scope_excess: "与范围中位数之差",
    industry_excess: "与行业中位数之差",
    scope_percentile: "范围分位",
    industry_percentile: "行业分位",
    index_return: "指数涨跌幅",
  }),
);

// 仅将已声明的名字和函数替换为展示文字。公式校验和计算只由本机服务执行。
export function readableFormula(expression: string, draft: ProgramDraft) {
  const aliases = new Map(draft.metrics.map((metric) => [metric.name, metricTitle(metric)]));
  return expression.replace(
    /[\p{L}_][\p{L}\p{N}_]*/gu,
    (token) => aliases.get(token) ?? operators.get(token) ?? token,
  );
}
