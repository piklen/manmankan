import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { ProgramResult, ResearchProgram } from "../api/client";
import { FactorEditor, FactorResults } from "./ProgramFactors";

type Options = NonNullable<ResearchProgram["analysis"]>["factors"];
type Report = NonNullable<NonNullable<ProgramResult["analysis"]>["factors"]>;
type Row = Report["results"][number];
const program: ResearchProgram = {
  title: "同日核对", sample_policy: "every", universe: "all", event: "close > 0",
  detail_limit: 1, detail_offset: 0, exclude_st: false, swing_reversal_pct: 5, lookback_days: 8,
  paths: { windows: [1, 3] },
};
const coverage = {
  events: 9, missing_factor: 1, missing_control: 1, singleton: 1, usable: 6, complete: 4, pending: 1, missing: 1,
};
const measure = { days: 1, mean: -0.125, std: null, ir: null, positive_ratio_pct: 0 };
const empty = { days: 0, mean: null, std: null, ir: null, positive_ratio_pct: null };
function row(field: string, window: number, period: Row["period"], rank: number): Row {
  return {
    field, window, period, ...coverage, dates: 2, crossing: period === "all" ? 1 : 0, crossing_complete: 0,
    too_few: 0, constant: 0, ic: measure, rank_ic: { ...measure, mean: rank }, spread_pp: { ...measure, mean: -3 },
    buckets: [
      { bucket: 1, assigned: 3, complete: 2, pending: 1, missing: 0, days: 1, mean_return_pct: 1, positive_ratio_pct: 50 },
      { bucket: 2, assigned: 3, complete: 2, pending: 0, missing: 1, days: 1, mean_return_pct: -2, positive_ratio_pct: 0 },
    ],
  };
}
const report: Report = {
  fields: ["成交", "日差"], windows: [1, 3], buckets: 2, min_members: 3, industry_neutral: true,
  size_field: "规模", validation_start: "2026-12-08", notes: ["仅供研究。"],
  results: [
    row("成交", 1, "all", -0.33), row("日差", 1, "all", -0.45),
    row("日差", 3, "all", -0.68), row("日差", 3, "validation", -0.12),
  ],
  correlations: [{
    left: "成交", right: "日差", period: "all", dates: 2, events: 9, matched: 4,
    pearson: measure, spearman: { ...measure, mean: -0.87 },
  }],
  daily: (["crossing", "validation"] as const).map((period, i) => ({
    ...coverage, date: ["2026-12-07", "2026-12-08"][i]!, field: "日差", window: 3, period,
    ic: -0.2, rank_ic: -0.1, assigned: [3, 3], counts: [2, 2], means_pct: [1, -2], spread_pp: -3,
  })),
};

afterEach(cleanup);

const change = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const table = (name: string) => within(screen.getByRole("table", { name }));

it("选择数值列并配置控制项、分期和明细，关闭时移除选项", () => {
  const changed = vi.fn();
  function Editor() {
    const [value, setValue] = useState<Options>();
    return (
      <FactorEditor value={value} fields={["close", "日差"]} capFields={["规模"]} windows={[1, 3]}
        onChange={(next) => { setValue(next); changed(next); }} />
    );
  }
  render(<Editor />);
  fireEvent.click(screen.getByLabelText("启用因子验证"));
  expect(screen.getByText(/观察后 1、3 个交易日/)).toBeVisible();
  fireEvent.click(screen.getByLabelText("验证因子 close"));
  expect(screen.getByLabelText("同时检查因子间相关")).toBeDisabled();
  fireEvent.click(screen.getByLabelText("验证因子 日差"));
  change("分组数（2–10）", "4");
  change("每日最少成员数", "10");
  change("控制对数市值", "规模");
  change("因子验证起点", "2026-12-08");
  for (const flag of ["按行业去均值", "同时检查因子间相关", "逐日明细"])
    fireEvent.click(screen.getByLabelText(flag));
  expect(changed).toHaveBeenLastCalledWith({
    fields: ["close", "日差"], buckets: 4, min_members: 10, industry_neutral: true, size_field: "规模",
    validation_start: "2026-12-08", daily: true, pairs: true,
  });
  fireEvent.click(screen.getByLabelText("启用因子验证"));
  expect(changed).toHaveBeenLastCalledWith(null);
  expect(screen.queryByLabelText("控制对数市值")).toBeNull();
});

it("上游字段被删除后保留显式移除入口，提示未设置窗口", () => {
  const onChange = vi.fn();
  const options = {
    fields: ["旧值"], buckets: 2, min_members: 3, daily: false, pairs: false,
    industry_neutral: false, size_field: "旧市值",
  };
  render(<FactorEditor fields={[]} capFields={[]} windows={[]} value={options} onChange={onChange} />);
  expect(screen.getByRole("alert")).toHaveTextContent("设置观察窗口");
  expect(screen.getByLabelText("控制对数市值")).toHaveDisplayValue("旧市值（已移除）");
  fireEvent.click(screen.getByLabelText("验证因子 旧值"));
  expect(onChange).toHaveBeenCalledWith({ ...options, fields: [] });
});

it("切换因子、窗口及验证期，同步核对同日相关、跨界、分组和逐日分母", () => {
  render(<FactorResults report={report} program={program} />);
  expect(screen.getByText(/控制对数市值 规模/)).toBeVisible();
  const overview = table("因子对照");
  expect(overview.getByRole("button", { name: "成交" })).toHaveAttribute("aria-pressed", "true");
  expect(table("同日因子相关").getByText("日差")).toBeVisible();
  fireEvent.click(overview.getByRole("button", { name: "日差" }));
  expect(table("同日因子相关").getByText("成交")).toBeVisible();
  expect(table("因子每日分布").getByText("-0.45")).toBeVisible();
  expect(table("因子分组").getByText("-2%")).toBeVisible();
  expect(screen.getByText(/行业内仅一名成员 1 次/)).toHaveTextContent("因子缺失 1 次");
  change("观察窗口", "1");
  expect(table("因子每日分布").getByText("-0.68")).toBeVisible();
  expect(table("因子逐日明细").getByText("跨界")).toBeVisible();
  change("统计时段", "validation");
  expect(screen.getByRole("heading", { name: "因子对照 · 验证期 · 后 3 日" })).toBeVisible();
  expect(table("因子每日分布").getByText("-0.12")).toBeVisible();
  expect(table("因子逐日明细").queryByText("跨界")).toBeNull();
  expect(table("因子逐日明细").getByText("2026-12-08")).toBeVisible();
  expect(screen.getByText(/跨界事件仅计入全期/)).toHaveTextContent("全期有 1 次可用事件跨界");
});

it("无有效日时区分无法计算和真实零值，精简结果不展示逐日表", () => {
  render(<FactorResults report={{
    ...report, validation_start: null, correlations: [], daily: undefined,
    results: [{ ...row("成交", 1, "all", 0), ic: empty, rank_ic: empty }],
  }} program={program} />);
  expect(screen.queryByLabelText("统计时段")).toBeNull();
  expect(screen.queryByRole("table", { name: "因子逐日明细" })).toBeNull();
  expect(screen.getByText(/没有可计算 IC/)).toBeVisible();
  expect(table("因子每日分布").getAllByText("0 / 2")).toHaveLength(2);
  expect(table("因子每日分布").getByText("0%")).toBeVisible();
});
