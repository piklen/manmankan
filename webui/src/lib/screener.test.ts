import { expect, it } from "vitest";
import type { StudyCondition, TrendSearchQuery } from "../api/client";
import {
  screenDraftToQuery,
  screenInputError,
  screenQueryToDraft,
} from "./screener";
import { conditionLabel, metricKey, windowError } from "./study";

const base: TrendSearchQuery = {
  universe: "all",
  exclude_st: false,
  swing_reversal_pct: 5,
};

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
