import { expect, it } from "vitest";
import type { StudyCondition, TrendSearchQuery } from "../api/client";
import {
  screenDraftToQuery,
  screenInputError,
  screenQueryToDraft,
} from "./screener";
import { conditionLabel, metricKey, windowError } from "./study";

it("完整保留行业内标点，仍能追加普通行业并拦截缺少右引号的输入", () => {
  const industries = ["农、林、牧、渔业", "行业，分类", '示例"组', "A,B"];
  const draft = screenQueryToDraft({ ...base, industries });
  expect(screenDraftToQuery(draft).industries).toEqual(industries);
  draft.industries += "、银行，银行";
  expect(screenInputError(draft)).toBeNull();
  expect(screenDraftToQuery(draft).industries).toEqual([...industries, "银行"]);
  draft.industries += ',"未写完';
  expect(screenInputError(draft)).toContain("双引号");
});

const base: TrendSearchQuery = {
  universe: "all",
  exclude_st: false,
  swing_reversal_pct: 5,
};

it("行业留空表示不限，输入空项时阻止筛选", () => {
  const draft = screenQueryToDraft(base);
  expect(screenInputError(draft)).toBeNull();
  expect(screenDraftToQuery(draft).industries).toEqual([]);
  for (const industries of [" ", "、", '""', ",，", ",通信", "电子、", "电子, ，通信", '电子,"",通信']) {
    expect(screenInputError({ ...draft, industries })).toContain("行业");
  }
});

it("keeps all price and volume parameters distinct, with equal consecutive windows but distinct moving averages", () => {
  const columns: NonNullable<TrendSearchQuery["columns"]> = [
    { field: "amount_yi", window: null },
    { field: "amount_mean_yi", window: 7 },
    { field: "amount_peak_ratio", window: 7 },
    { field: "up_down_volume_ratio", window: 7 },
    { field: "prior_high_gap_pct", window: 7 },
    { field: "high_distance_pct", window: 7 },
    { field: "low_distance_pct", window: 7 },
    { field: "higher_high_days", window: 7 },
    { field: "higher_low_days", window: 7 },
    { field: "range_pct", window: 7 },
    { field: "volatility_pct", window: 7 },
    { field: "volume_mean_ratio", window: 7, secondary: 7 },
    { field: "amount_mean_ratio", window: 7, secondary: 21 },
    { field: "ma_gap_abs_pct", window: 7, secondary: 21 },
  ];
  const draft = screenQueryToDraft({ ...base, columns });
  expect(screenInputError(draft)).toBeNull();
  expect(screenDraftToQuery(draft).columns).toEqual(columns);
  expect(windowError("volume_mean_ratio", {window:"7", secondary:"1"})).toBeTruthy();
  expect(windowError("ma_gap_abs_pct", {window:"7", secondary:"7"})).toBeTruthy();
});

it("preserves both parameters in a 32-rule screen, including columns with independent lookbacks", () => {
  const dual = [
    { field: "ma_spread_pct", window: 5, secondary: 10 },
    { field: "ma_change_pct", window: 20, secondary: 5 },
    { field: "positive_segments", window: 5, secondary: 4 },
    { field: "past_return_pct", window: 20, secondary: 40 },
    { field: "return_ex_top_pct", window: 20, secondary: 1 },
  ] as const;
  const columns: NonNullable<TrendSearchQuery["columns"]> = [
    ...dual,
    { field: "ma_close", window: 10 },
    { field: "turnover_max_pct", window: 5 },
    { field: "free_turnover_rate", window: null },
    { field: "free_turnover_mean_pct", window: 10 },
    { field: "free_turnover_max_pct", window: 20 },
    { field: "top_list_days", window: 5 },
    { field: "hm_detail_days", window: 5 },
    { field: "limit_up_touch_days", window: 5 },
    ...Array.from({ length: 19 }, (_, index) => ({
      field: "past_return_pct" as const,
      window: 20,
      secondary: index + 1,
    })),
  ];
  const conditions: StudyCondition[] = columns.map((column) => ({
    ...column,
    operator: "gte",
    value: 0,
  }));
  const draft = screenQueryToDraft({ ...base, columns, conditions });
  expect(screenInputError(draft)).toBeNull();
  expect(screenDraftToQuery(draft)).toMatchObject({ columns, conditions });
  expect(new Set(columns.map(metricKey)).size).toBe(32);
  expect(new Set(columns.map(conditionLabel)).size).toBe(32);
  draft.conditions.push(draft.conditions[0]!);
  expect(screenInputError(draft)).toMatch(/32 项/);
  draft.columns.push(draft.columns[0]!);
  expect(screenInputError(draft)).toMatch(/32 个/);
});

it("rejects missing or invalid secondary values and never sends one after changing to a single window", () => {
  expect(
    windowError("ma_spread_pct", { window: "5", secondary: "5" }),
  ).toBeTruthy();
  expect(windowError("ma_change_pct", { window: "20" })).toBeTruthy();
  expect(
    windowError("past_return_pct", { window: "20", secondary: "0" }),
  ).toBeTruthy();
  expect(
    windowError("return_ex_top_pct", { window: "20", secondary: "20" }),
  ).toBeTruthy();
  expect(
    windowError("positive_segments", { window: "18", secondary: "60" }),
  ).toBeNull();
  expect(
    windowError("positive_segments", { window: "19", secondary: "60" }),
  ).toBeTruthy();
  const draft = screenQueryToDraft({
    ...base,
    columns: [{ field: "past_return_pct", window: 20, secondary: 5 }],
  });
  draft.columns[0]!.field = "ma_close";
  expect(screenDraftToQuery(draft).columns).toEqual([
    { field: "ma_close", window: 20 },
  ]);
});
