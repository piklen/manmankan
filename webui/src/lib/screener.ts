import type {
  StudyCondition,
  StudyQuery,
  TrendSearchQuery,
  TrendSearchResult,
} from "../api/client";
import {
  ENUM_VALUES,
  FIELDS,
  MAX_METRICS,
  metricKey,
  windowDraft,
  windowError,
  windowValues,
  parseCodes,
  SWING_FIELDS,
  swingInputError,
  type ConditionDraft,
  type MetricDraft,
} from "./study";

export const DAY_OPERATORS = { gte: "至少", eq: "恰好", lte: "最多" } as const;
export type Board = NonNullable<TrendSearchQuery["boards"]>[number];
export const BOARD_LABELS: Record<Board, string> = {
  main: "主板",
  chinext: "创业板",
  star: "科创板",
  bse: "北交所",
};
export type ColumnDraft = MetricDraft & { field: StudyCondition["field"] };
export type ScreenerDraft = {
  literal?: boolean;
  universe: StudyQuery["universe"];
  codes: string;
  industries: string;
  boards: Board[];
  columns: ColumnDraft[];
  excludeSt: boolean;
  asOf: string;
  compareMode: "none" | "previous_session" | "date";
  compareDate: string;
  conditions: ConditionDraft[];
  referenceSymbol: string;
  referenceDate: string;
  swingReversal: string;
};
export const blankScreenDraft = (): ScreenerDraft => ({
  universe: "all",
  codes: "",
  industries: "",
  boards: [],
  columns: [],
  excludeSt: false,
  asOf: "",
  compareMode: "none",
  compareDate: "",
  conditions: [],
  referenceSymbol: "",
  referenceDate: "",
  swingReversal: "5",
});
export const directionalDays = new Set<StudyCondition["field"]>([
  "up_days",
  "down_days",
  "previous_up_days",
  "previous_down_days",
  "bull_days",
  "bear_days",
  "joint_up_days",
]);
export const countedDays = new Set<StudyCondition["field"]>([
  "rising_days",
  "falling_days",
  "bull_count",
  "bear_count",
  "top_list_days",
  "hm_detail_days",
  "limit_up_touch_days",
  "higher_high_days",
  "higher_low_days",
]);

export function blankCondition(
  id: number,
  field: StudyCondition["field"],
): ConditionDraft {
  return {
    id,
    field,
    value: "",
    window: "",
    secondary: "",
    operator: ENUM_VALUES[field]
      ? "eq"
      : field === "shape_distance"
        ? "lte"
        : "gte",
  };
}

export function conditionInputError(
  conditions: ConditionDraft[],
  literal = false,
): string | null {
  for (const item of conditions) {
    if (!item.field) return "请选择条件字段。";
    if (
      ENUM_VALUES[item.field] &&
      (item.operator !== "eq" || !ENUM_VALUES[item.field]?.[item.value])
    )
      return "请选择明确的波段结构或方向。";
    if (!item.value.trim() || !Number.isFinite(Number(item.value)))
      return "请填写每个条件的数值。";
    const error = windowError(item.field, item);
    if (error) return error;
    // 外部条件逐条照原数值比较，包含“恰好 0 天”等明确指定的边界。
    if (literal) continue;
    const value = Number(item.value);
    if (item.field === "trend_efficiency" && (value < 0 || value > 1))
      return "趋势效率请填写 0–1 之间的数值。";
    if (
      ["candle_balance", "swing_count"].includes(item.field) &&
      !Number.isInteger(value)
    )
      return "数量请填写整数。";
    if (item.field === "swing_count" && value < 0)
      return "已完成波段数量不能小于 0。";
    if (
      item.field === "positive_segments" &&
      (!Number.isInteger(value) || value < 0 || value > Number(item.secondary))
    )
      return "上涨段数请填写 0 到总段数之间的整数。";
    if (
      directionalDays.has(item.field) &&
      (!Number.isInteger(value) || value < 1)
    )
      return "连续段天数请填写至少 1 天的整数。";
    if (countedDays.has(item.field) && (!Number.isInteger(value) || value < 0))
      return "区间涨跌天数请填写非负整数。";
    if (
      (countedDays.has(item.field) || item.field === "candle_balance") &&
      Math.abs(value) > Number(item.window)
    )
      return "区间天数不能超过观察窗口。";
  }
  return null;
}

export function compileConditions(
  conditions: ConditionDraft[],
  literal = false,
): StudyCondition[] {
  return conditions.flatMap((item) => {
    const field = item.field as StudyCondition["field"];
    const condition: StudyCondition = {
      ...windowValues(field, item),
      operator: item.operator,
      value: Number(item.value),
    };
    // “最多 N 天的上涨段”仍须是上涨段，界面同时显示 1–N 天的范围。
    return !literal && directionalDays.has(field) && item.operator === "lte"
      ? [{ field, operator: "gt" as const, value: 0, window: null }, condition]
      : [condition];
  });
}

export function conditionsToDraft(
  conditions: StudyCondition[],
  literal = false,
): ConditionDraft[] {
  return conditions
    .filter(
      (item) =>
        literal ||
        !(
          directionalDays.has(item.field) &&
          item.operator === "gt" &&
          item.value === 0 &&
          conditions.some(
            (other) =>
              other.field === item.field &&
              other.operator === "lte" &&
              other.value >= 1,
          )
        ),
    )
    .map((item, index) => ({
      id: index + 1,
      field: item.field,
      operator: item.operator,
      value: String(item.value),
      ...windowDraft(item),
    }));
}

function comparisonInputError(draft: ScreenerDraft): string | null {
  if (draft.compareMode !== "date") return null;
  if (!draft.compareDate) return "请填写明确的对照日期。";
  return draft.asOf && draft.compareDate >= draft.asOf
    ? "对照日期必须早于当前截止日期。"
    : null;
}

// 行业本身可以含有标点。只给需要转义的名称加双引号，手动追加行业时仍可用顿号。
export function industryToken(name: string) {
  return /[、,，"]/.test(name) ? '"' + name.replaceAll('"', '""') + '"' : name;
}

function industryList(input: string) {
  const names = new Set<string>();
  let token = "";
  let quoted = false;
  for (let i = 0; i < input.length; i++) {
    const c = input[i];
    if (c === '"') {
      if (quoted && input[i + 1] === '"') {
        token += '"';
        i++;
      } else {
        quoted = !quoted;
      }
    } else if (!quoted && (c === "、" || c === "," || c === "，")) {
      names.add(token.trim());
      token = "";
    } else {
      token += c;
    }
  }
  // 只有清空输入框才表示不限行业。保留空项，让校验提示用户修正。
  if (input !== "") names.add(token.trim());
  return { names: [...names], quoted };
}

export function screenInputError(
  draft: ScreenerDraft,
  literal = draft.literal ?? false,
): string | null {
  if (
    draft.universe === "codes" &&
    (!parseCodes(draft.codes).length ||
      parseCodes(draft.codes).some((code) => !/^\d{6}$/.test(code)))
  )
    return "请填写至少一个 6 位股票代码。";
  const industries = industryList(draft.industries);
  if (industries.quoted) return "行业名称缺少配对的双引号。";
  if (industries.names.includes("")) return "行业不能包含空项，请补全名称或清空行业栏。";
  if (draft.columns.length > MAX_METRICS)
    return `最多支持 ${MAX_METRICS} 个展示列。`;
  const seen = new Set<string>();
  for (const column of draft.columns) {
    const error = windowError(column.field, column);
    if (error) return `展示列 · ${FIELDS[column.field].label} · ${error}`;
    const key = metricKey(windowValues(column.field, column));
    if (seen.has(key)) return "展示列重复，请调整窗口或移除重复列。";
    seen.add(key);
  }
  const swingError = swingInputError(
    [...draft.conditions, ...draft.columns],
    draft.swingReversal,
  );
  if (swingError) return swingError;
  const comparisonError = comparisonInputError(draft);
  if (comparisonError) return comparisonError;
  const error = conditionInputError(draft.conditions, literal);
  if (error) return error;
  if (
    draft.conditions.some((item) => item.field === "shape_distance") &&
    (!/^\d{6}$/.test(draft.referenceSymbol) || !draft.referenceDate)
  )
    return "形态筛选需要明确的参照股票与日期。";
  if (compileConditions(draft.conditions, literal).length > MAX_METRICS)
    return `最多支持 ${MAX_METRICS} 项条件，请减少条件。`;
  return null;
}

export function screenDraftToQuery(
  draft: ScreenerDraft,
  literal = draft.literal ?? false,
): TrendSearchQuery {
  const reversal = Number(draft.swingReversal);
  const keepScale =
    literal ||
    [...draft.conditions, ...draft.columns].some(
      (item) => item.field && SWING_FIELDS.has(item.field),
    );
  return {
    universe: draft.universe,
    codes: draft.universe === "codes" ? parseCodes(draft.codes) : [],
    boards: draft.boards,
    columns: draft.columns.map((item) => windowValues(item.field, item)),
    industries: industryList(draft.industries).names,
    exclude_st: Boolean(draft.excludeSt),
    as_of: draft.asOf || null,
    compare_to:
      draft.compareMode === "previous_session"
        ? "previous_session"
        : draft.compareMode === "date"
          ? draft.compareDate
          : null,
    conditions: compileConditions(draft.conditions, literal),
    // 删除最后一个波段条件后隐藏幅度输入；有效的共享尺度仍供其他条件组使用。
    swing_reversal_pct:
      keepScale && reversal > 0 && reversal < 100 ? reversal : 5,
    reference: draft.conditions.some((item) => item.field === "shape_distance")
      ? { symbol: draft.referenceSymbol, as_of: draft.referenceDate }
      : null,
  };
}

export function screenQueryToDraft(
  query: TrendSearchQuery,
  literal = false,
): ScreenerDraft {
  return {
    literal,
    universe: query.universe,
    codes: (query.codes ?? []).join(", "),
    industries: (query.industries ?? []).map(industryToken).join("、"),
    boards: query.boards ?? [],
    columns: (query.columns ?? []).map((item) => ({
      field: item.field,
      ...windowDraft(item),
    })),
    excludeSt: Boolean(query.exclude_st),
    asOf: query.as_of ?? "",
    compareMode: !query.compare_to
      ? "none"
      : query.compare_to === "previous_session"
        ? "previous_session"
        : "date",
    compareDate:
      query.compare_to && query.compare_to !== "previous_session"
        ? query.compare_to
        : "",
    conditions: conditionsToDraft(query.conditions ?? [], literal),
    referenceSymbol: query.reference?.symbol ?? "",
    referenceDate: query.reference?.as_of ?? "",
    swingReversal: String(query.swing_reversal_pct ?? 5),
  };
}

export function historicalQuery(
  result: TrendSearchResult,
  title: string,
): StudyQuery {
  const scoped = Boolean(
    result.query.industries?.length ||
      result.query.boards?.length ||
      result.query.exclude_st,
  );
  return {
    title,
    universe: scoped ? "codes" : result.query.universe,
    codes: scoped ? result.scope_codes : (result.query.codes ?? []),
    as_of: result.as_of,
    conditions: result.query.conditions ?? [],
    reference: result.query.reference ?? null,
    swing_reversal_pct: result.query.swing_reversal_pct,
    lookback_days: 120,
    forward_days: 5,
    sample_policy: "first",
  };
}
