import type { ResearchProgram } from "../api/client";
import { dimensionsError, type Dimensions } from "../components/ProgramDimensions";
import { auditError } from "../components/ProgramAudit";
import { screenDraftToQuery, screenInputError, screenQueryToDraft, type ColumnDraft } from "./screener";
import {
  conditionLabel,
  FIELDS,
  parseCodes,
  swingInputError,
  windowDraft,
  windowError,
  windowValues,
} from "./study";

export const groupingLabels = {
  none: "不分组",
  industry: "按行业",
  month: "按事件月",
  date: "按事件日",
  buckets: "按数值区间",
};
export const barNames = {
  open: "开盘价",
  high: "最高价",
  low: "最低价",
  close: "收盘价",
  volume: "成交量",
};

export function programDraft(program: ResearchProgram) {
  const { universe, codes, boards, industries, exclude_st, as_of, analysis } = program;
  const breakdown = analysis?.breakdown;
  const groups = breakdown && typeof breakdown === "object" ? breakdown : null;
  const grouping: keyof typeof groupingLabels =
    typeof breakdown === "string" ? breakdown : groups ? "buckets" : "none";
  return {
    title: program.title,
    note: program.note,
    frozenScope: program.frozen_scope ?? undefined,
    dimensions: {
      market: program.market,
      inputs: program.inputs,
      historical_scope: program.historical_scope,
      execution: program.execution,
      sweep: program.sweep,
    } as Dimensions,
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
    offset: String(program.detail_offset ?? 0),
    hasAnalysisObject: analysis != null,
    only: Boolean(analysis?.only),
    audit: analysis?.audit,
    profiles: analysis?.profiles,
    factors: analysis?.factors,
    similar: analysis?.similar,
    segments: analysis?.segments,
    timeline: Boolean(analysis?.timeline),
    compare: analysis?.compare ?? [],
    grouping,
    bucketMetric: groups?.metric ?? "",
    bucketCuts: groups?.cuts.join(", ") ?? "",
    commonWindows: Boolean(analysis?.common_windows),
    explain: analysis?.explain?.join(", ") ?? "",
    sampleDates: analysis?.sample_dates?.join(", ") ?? "",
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

function splitList(value: string) {
  return value.split(/[\s,，、;；]+/).filter(Boolean);
}

export function pathWindows(value: string) {
  return [...new Set(splitList(value).map(Number))];
}

export function pathWindowsError(windows: number[]) {
  if (
    !windows.length ||
    windows.length > 8 ||
    windows.some((n) => !Number.isInteger(n) || n < 1 || n > 120)
  )
    return "后续窗口最多 8 个，分别填写 1–120 个交易日。";
  return null;
}

export function hasStandardAnalysis(draft: ProgramDraft) {
  return Boolean(
    draft.timeline ||
      draft.compare.length ||
      draft.grouping !== "none" ||
      draft.commonWindows ||
      draft.explain.trim() ||
      draft.sampleDates.trim(),
  );
}

export function researchFields(draft: ProgramDraft) {
  const rules = draft.rules.map(r => r.name.trim());
  const inputs = Object.entries(draft.dimensions.inputs ?? {});
  const fields = new Set([
    ...Object.keys(barNames), ...draft.metrics.map(m => m.name.trim()), ...rules,
    ...inputs.map(([name]) => name), ...Object.keys(draft.dimensions.market ?? {}),
  ]);
  const capFields = draft.metrics.filter(m => m.field === "market_cap_yi").map(m => m.name.trim());
  for (const [name, input] of inputs) {
    if (input.kind === "valuation" && ["total_mv", "circ_mv"].includes(input.field)) capFields.push(name);
  }
  return { rules, fields: [...fields].filter(Boolean), capFields };
}

function researchError(draft: ProgramDraft, windows: number[]) {
  const { audit, profiles, factors, similar, segments, dimensions } = draft;
  if (draft.only) {
    if (!audit && !profiles && !factors && !similar && !segments && !draft.timeline && !draft.explain.trim())
      return "仅做专项分析时，请先启用一项分析、逐日变化或逐股核查。";
    if (draft.compare.length || draft.grouping !== "none" || draft.commonWindows || dimensions.sweep || dimensions.execution)
      return "独立对照、分组、共同样本、参数实验或成交模拟需要取消「仅做专项分析」。";
    if (draft.rise || draft.fall || draft.drawdown) return "设置了路径阈值，请取消「仅做专项分析」。";
  }
  const { rules, fields, capFields } = researchFields(draft);
  const valid = (n: number, low: number, high: number) => Number.isInteger(n) && n >= low && n <= high;
  const issue = auditError(audit, rules, windows);
  if (issue) return issue;
  if (segments) {
    if (!valid(segments.window, 1, 120)) return "风格与题材的滚动窗口请填 1–120。";
    if (!valid(Object.keys(segments.groups).length, 1, 32)) return "请为风格与题材指定 1 至 32 组。";
    if (Object.values(segments.groups).some(g => g.rule && !rules.includes(g.rule)))
      return "风格与题材的分组步骤已更名或移除，请重新选择。";
  }
  if (profiles) {
    if (profiles.windows && (!valid(profiles.windows.length, 1, 8) || profiles.windows.some(n => !valid(n, 1, 252))))
      return "走势对比请设置 1 至 8 个窗口，分别填写 1–252 个交易日。";
    if (profiles.columns?.some(f => !fields.includes(f))) return "走势对比列已更名或移除，请重新选择。";
    if (profiles.codes?.some(code => !/^\d{6}$/.test(code)) || (profiles.reference && !/^\d{6}$/.test(profiles.reference)))
      return "走势对比请使用六位股票代码。";
    if (!valid(profiles.limit, 1, 200) || !valid(profiles.offset, 0, 10000)) return "走势对比的每页条数或跳过条数有误。";
  }
  if (factors) {
    if (!windows.length) return "因子验证需要填写事件后观察天数。";
    if (!valid(factors.fields.length, 1, 32) || factors.fields.some(f => !fields.includes(f)))
      return "请为因子验证选择 1 至 32 个已定义的数值变量。";
    if (factors.size_field && !capFields.includes(factors.size_field)) return "请重新选择用作控制变量的市值字段。";
    if (!valid(factors.buckets, 2, 10) || !valid(factors.min_members, 3, 10000))
      return "因子分组数请填 2–10，最少成员数请填 3–10000。";
  }
  if (similar) {
    if (!/^\d{6}$/.test(similar.reference)) return "相似案例需要一个六位参照代码。";
    if (!valid(similar.window, 2, 120) || !valid(similar.limit, 1, 200))
      return "相似案例的窗口请填 2–120，案例数请填 1–200。";
    const extra = Object.entries(similar.fields ?? {});
    if (extra.length > 12 || extra.some(([f]) => !fields.includes(f))) return "相似案例最多使用 12 个已定义的附加变量。";
    if ([similar.price_scale, similar.volume_scale, similar.max_distance, ...extra.map(([,v]) => v)]
        .some(v => v != null && !(v > 0 && v <= 1e12))) return "相似性尺度和距离上限请填写正数。";
  }
  return null;
}

function analysisError(draft: ProgramDraft, names: string[], windowCount: number) {
  if (draft.commonWindows && !windowCount) return "统计共同样本需要填写事件后观察天数。";
  if (draft.compare.length > 12) return "最多同时对照 12 个步骤。";
  if (draft.compare.some((name) => !draft.rules.some((rule) => rule.name.trim() === name)))
    return "对照步骤已更名或移除，请在对照设置中重新选择。";
  if (draft.grouping === "buckets") {
    if (!names.includes(draft.bucketMetric) && !Object.hasOwn(barNames, draft.bucketMetric))
      return "请选择数值分组字段。";
    const cuts = splitList(draft.bucketCuts).map(Number);
    if (
      !cuts.length ||
      cuts.length > 20 ||
      cuts.some((n, i) => !Number.isFinite(n) || (i > 0 && n <= cuts[i - 1]!))
    )
      return "请按从小到大的顺序填写 1–20 个分界值，不能重复。";
  }
  const codes = parseCodes(draft.explain);
  if (
    codes.length > 50 ||
    codes.some((code) => !/^\d{6}$/.test(code)) ||
    (!codes.length && draft.explain.trim())
  )
    return "逐股核查最多填写 50 个六位股票代码。";
  const dates = splitList(draft.sampleDates);
  if (
    dates.length > 1260 ||
    (!dates.length && draft.sampleDates.trim()) ||
    dates.some(
      (date) =>
        !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
        !Number.isFinite(Date.parse(date)) ||
        new Date(date).toISOString().slice(0, 10) !== date,
    )
  )
    return "入样日期最多 1260 个，请按 YYYY-MM-DD 填写有效日期。";
  if (draft.scope.asOf && dates.some((date) => date > draft.scope.asOf))
    return "入样日期不能晚于截止日。";
  return null;
}

export function programError(draft: ProgramDraft) {
  const dimIssue = dimensionsError(draft.dimensions);
  if (dimIssue) return dimIssue;
  if (draft.dimensions.historical_scope && (draft.frozenScope || draft.scope.universe === "personal"))
    return "历史范围请选择全市场或指定代码，并先解除固定范围。";
  if ((draft.dimensions.sweep || draft.dimensions.execution) && !draft.windows.trim())
    return "参数实验和成交模拟需要填写事件后观察天数。";
  const scopeError = screenInputError(draft.scope);
  if (scopeError) return scopeError;
  if (draft.frozenScope && !draft.scope.asOf) return "范围已固定，请在「范围与日期」填写截止日期。";
  const swingError = swingInputError(draft.metrics, draft.scope.swingReversal);
  if (swingError) return swingError;
  if (!draft.title.trim()) return "请填写程序名称。";
  if (draft.note && (!draft.note.question.trim() || !draft.note.revision.trim()))
    return "请填写研究问题和实验版本，或移除研究备注。";
  const between = (value: number, min: number, max: number) =>
    Number.isInteger(value) && value >= min && value <= max;
  if (!between(Number(draft.lookback), 1, 1260)) return "历史范围请填写 1–1260 个交易日。";
  if (!between(Number(draft.limit), 1, 5000)) return "事件明细条数请填写 1–5000 之间的整数。";
  if (!between(Number(draft.offset), 0, 12600000)) return "跳过明细条数请填写 0–12600000 之间的整数。";
  const windows = pathWindows(draft.windows);
  if (!windows.length && draft.policy === "non_overlapping") return "采用不重叠取样时需要填写后续窗口。";
  const windowIssue = pathWindowsError(windows);
  if (draft.windows.trim() && windowIssue) return windowIssue;
  if (!windows.length && (draft.rise || draft.fall || draft.drawdown))
    return "请添加后续窗口，或清空路径阈值。";
  if (
    [draft.rise, draft.fall, draft.drawdown].some((value) => value && !(Number(value) > 0)) ||
    Number(draft.drawdown) >= 100 ||
    Number(draft.fall) >= 100
  )
    return "路径阈值用正数，回撤和下跌幅度均应小于 100%。";
  const names = [
    ...draft.metrics.map((item) => item.name.trim()),
    ...draft.rules.map((item) => item.name.trim()),
    ...Object.keys(draft.dimensions.inputs ?? {}),
    ...Object.keys(draft.dimensions.market ?? {}),
  ];
  if (names.some((name) => !name)) return "请给每个指标和计算步骤命名。";
  if (new Set(names).size !== names.length) return "指标和计算步骤的名称不能重复。";
  for (const metric of draft.metrics) {
    const issue = windowError(metric.field, metric);
    if (issue) return `${metric.name} · ${issue}`;
  }
  if (draft.rules.some((rule) => !rule.expression.trim())) return "请填写每个计算步骤的公式。";
  if (!draft.event.trim()) return "请填写事件条件。";
  return analysisError(draft, names, windows.length) ?? researchError(draft, windows);
}

export function compileProgram(draft: ProgramDraft): ResearchProgram {
  const { universe, codes, boards, industries, exclude_st, as_of } = screenDraftToQuery(draft.scope);
  const windows = pathWindows(draft.windows);
  return {
    title: draft.title.trim(),
    note: draft.note,
    frozen_scope: draft.frozenScope,
    ...draft.dimensions,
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
    detail_offset: Number(draft.offset),
    analysis:
      draft.hasAnalysisObject || hasStandardAnalysis(draft) || draft.audit || draft.factors || draft.profiles || draft.similar || draft.segments || draft.only
        ? {
            only: draft.only,
            audit: draft.audit,
            profiles: draft.profiles,
            factors: draft.factors,
            similar: draft.similar,
            segments: draft.segments,
            timeline: draft.timeline,
            compare: draft.compare,
            breakdown:
              draft.grouping === "buckets"
                ? { metric: draft.bucketMetric, cuts: splitList(draft.bucketCuts).map(Number) }
                : draft.grouping === "none"
                  ? null
                  : draft.grouping,
            common_windows: draft.commonWindows,
            explain: parseCodes(draft.explain),
            sample_dates: [...new Set(splitList(draft.sampleDates))],
          }
        : null,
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
    ...barNames,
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
    median: "中位数",
    sum_of: "合计",
    stdev: "样本标准差",
    corr: "相关系数",
    percentile: "历史百分位",
    atr: "平均真实波幅",
    value_when: "上次成立时的值",
    where: "按条件取值",
    lowest: "最低",
    highest: "最高",
    abs: "绝对值",
    scope_excess: "与范围中位数之差",
    industry_excess: "与行业中位数之差",
    scope_percentile: "范围分位",
    industry_percentile: "行业分位",
    scope_share: "范围成立占比",
    industry_share: "行业成立占比",
    scope_mean: "范围均值",
    industry_mean: "行业均值",
    scope_rank: "范围条件排名",
    industry_rank: "行业条件排名",
    index_return: "指数涨跌幅",
    etf_return: "ETF 涨跌幅",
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
