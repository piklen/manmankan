import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { ProgramResult, ResearchProgram } from "../api/client";
import { ProfileEditor, ProfileResults } from "./ProgramProfiles";

type Options = NonNullable<ResearchProgram["analysis"]>["profiles"];
type Report = NonNullable<NonNullable<ProgramResult["analysis"]>["profiles"]>;
type Row = Report["rows"][number];
type Period = Row["windows"][number];

afterEach(cleanup);

const input = (title: string, value: string) =>
  fireEvent.change(screen.getByLabelText(title), { target: { value } });

it("只提交启用的对比，保留前导零、中文分隔符和独立展示范围", () => {
  const save = vi.fn();
  function Editor() {
    const [value, set] = useState<Options>();
    return <ProfileEditor fields={["close", "换手"]} value={value} onChange={(next) => {
      save(next);
      set(next);
    }} />;
  }
  render(<Editor />);
  const enable = screen.getByLabelText("开启走势与同行对比");
  expect(screen.queryByLabelText("回看窗口")).toBeNull();
  fireEvent.click(enable);
  expect(screen.getByLabelText("回看窗口")).toHaveValue("5, 20, 60");
  expect(screen.getByLabelText("动能与量价")).toBeChecked();
  input("回看窗口", "2，");
  expect(screen.getByLabelText("回看窗口")).toHaveValue("2，");
  input("回看窗口", "2，253");
  expect(screen.getByRole("alert")).toHaveTextContent("252");
  input("回看窗口", "2，5");
  input("展示代码", "000001、000002 000001");
  input("参照代码", "0000");
  expect(screen.getByRole("alert")).toHaveTextContent("六位数字");
  input("参照代码", "000003");
  input("起始偏移", "1");
  input("每页数量", "2");
  for (const title of ["动能与量价", "行业扩散", "收盘波段", "收盘价", "换手"]) {
    fireEvent.click(screen.getByLabelText(title));
  }
  expect(screen.queryByRole("alert")).toBeNull();
  expect(save).toHaveBeenLastCalledWith({
    windows: [2, 5], codes: ["000001", "000002"], reference: "000003",
    columns: ["close", "换手"], offset: 1, limit: 2, details: false, industries: true, swings: true,
  });
  fireEvent.click(enable);
  expect(save).toHaveBeenLastCalledWith(null);
});

const program: ResearchProgram = {
  title: "走势", exclude_st: false, universe: "all", swing_reversal_pct: 5,
  lookback_days: 1, sample_policy: "every", detail_limit: 20, detail_offset: 0, event: "close > open",
  analysis: {
    only: true, timeline: false, common_windows: false,
    profiles: { columns: ["volume"], windows: [3, 5], details: true, industries: true, swings: true, offset: 0, limit: 3 },
  },
};
const scope = { count: 9, rank: 2, median_delta: 3.25, percentile: 87.5, paired: 7, percentile_change_pp: 16.67 };
const industry = { count: 1, rank: 1, median_delta: null, percentile: null, paired: 1, percentile_change_pp: null };
const recent: Period = {
  window: 3, start_date: "2026-04-27", previous_start_date: "2026-04-22", scope, industry,
  return_pct: 2.5, previous_return_pct: -4, change_pp: 6.5, reference_pp: -1, missing_date: null,
  path: {
    up_days: 2, down_days: 1, efficiency: 0.2, volatility_pct: 4.1,
    best_date: "2026-04-28", best_day_pct: 7, without_best_pct: -4.21, overnight_pct: 0.5, intraday_pct: 1.99,
    max_drawdown_pct: -5, peak_date: "2026-04-28", trough_date: "2026-04-29", end_drawdown_pct: -4.21,
    recovery_date: null, recovery_days: null, volume_days: 3, volume_ratio: 1.8,
    volume_percentile: 100, up_down_volume_ratio: 1.2,
  },
  swings: {
    reversal_pct: 5, direction: -1, structure: null, start_confirmed: true, completed: [],
    current: { start_date: "2026-04-28", end_date: "2026-04-30", days: 2, return_pct: -4.21, confirmed_at: null },
    current_extreme_date: "2026-04-29",
  },
};
const longer: Period = {
  ...recent, window: 5, start_date: "2026-04-23", previous_start_date: null,
  return_pct: 4.5, previous_return_pct: null, change_pp: null, reference_pp: null,
  path: null, swings: null,
};
const row: Row = {
  symbol: "000001", name: "样本甲", industry: "材料", close: 10.25, in_scope: true, matched: false,
  columns: { volume: { value: 4500, reference_delta: -250, scope, industry: null } }, windows: [recent, longer],
};
const reference: Row = {
  ...row, name: "样本乙", symbol: "000002", matched: null, industry: null,
  columns: { volume: { value: 4750, reference_delta: 0, scope, industry: null } },
  windows: [{ ...recent, return_pct: 3.5, reference_pp: 0, industry: null, path: null, swings: null,
    scope: { ...scope, rank: 1, percentile: 100, median_delta: 4.25 } },
    { ...longer, return_pct: null, missing_date: "2026-04-24", industry: null }],
};
const outside: Row = {
  symbol: "000003", name: null, industry: null, matched: null, close: null, in_scope: false, windows: [], columns: {},
};
const group = {
  total: 10, matched: 3, evaluated: 8, industry: null,
  windows: [3, 5].map((window) => ({
    window, available: 9, positive: 4, positive_pct: 44.44, median_return_pct: -0.75, relative_pp: null,
    max_gain_share_pct: 46.9, paired: 7, previous_positive_pct: 14.29, current_positive_pct: 42.86,
    breadth_delta_pp: 28.57, became_positive: 2, ceased_positive: 0,
  })),
};
const report: Report = {
  as_of: "2026-04-30", basis: "historical", total: group.total, matched: group.matched, unclassified: 1,
  selected: 8, offset: 0, limit: 2, truncated: true, reference, rows: [row, outside],
  scope: group, industries: [{ ...group, industry: "材料" }],
};
function display(overrides: Partial<Report> = {}) {
  render(<MemoryRouter><ProfileResults report={{ ...report, ...overrides }} program={program} /></MemoryRouter>);
}
const table = (name: string) => within(screen.getByRole("table", { name }));

it("逐股、逐列与多窗核对，区分未命中、未知、范围外和收盘缺口", () => {
  display();
  const comparison = table("逐股对比");
  expect(comparison.getByText("范围外")).toBeVisible();
  expect(comparison.getByText("2 / 9")).toBeVisible();
  expect(comparison.getByText("87.5%")).toBeVisible();
  expect(comparison.getByText("较中位 3.25 个百分点")).toBeVisible();
  expect(screen.getByText(/将起始偏移设为 2/)).toBeVisible();
  expect(screen.getByRole("button", { name: /样本甲.*未命中/ })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("link", { name: "查看截止日日线" })).toHaveAttribute("href", "/stock/000001?date=2026-04-30");
  expect(screen.getByText("截至期末未收复")).toBeVisible();
  expect(table("收盘波段").getByText("未完成")).toBeVisible();
  input("对比数值", "volume");
  expect(comparison.getByText("4,500")).toBeVisible();
  expect(comparison.getByText("-250")).toBeVisible();
  fireEvent.click(comparison.getByRole("button", { name: /样本乙.*条件未知/ }));
  expect(screen.getByRole("link")).toHaveAttribute("href", "/stock/000002?date=2026-04-30");
  fireEvent.click(table("多窗口涨跌与百分位变化").getByRole("button", { name: "近 5 日" }));
  expect(screen.getByLabelText("走势窗口")).toHaveValue("5");
  expect(screen.getByText(/首个收盘缺口在 2026-04-24/)).toBeVisible();
  expect(screen.queryByText("动能来源")).toBeNull();
  input("走势窗口", "3");
  expect(screen.queryByText(/首个收盘缺口/)).toBeNull();
});

it("行业扩散分开列示完整窗口和同组可比成员，页内参照只列一次", () => {
  display({ rows: [reference, row] });
  expect(table("逐股对比").getAllByRole("row")).toHaveLength(3);
  const group = table("行业扩散与集中度").getAllByRole("row")[1]!;
  expect(group).toHaveTextContent("4 / 9 只");
  expect(group).toHaveTextContent("7 只");
  expect(group).toHaveTextContent("28.57 个百分点");
  expect(group).toHaveTextContent("转正 2 · 转非正 0");
  expect(screen.getByText(/1 只缺少行业归属/)).toBeVisible();
});

it("无命中且参照不在范围时仍可查范围汇总，不展示虚假的逐股证据", () => {
  display({ rows: [], reference: outside, selected: 0, matched: 0, industries: [] });
  expect(screen.getByText(/截止日无命中/)).toBeVisible();
  expect(screen.getByText(/无法计算参照差/)).toBeVisible();
  expect(screen.queryByRole("link")).toBeNull();
  expect(table("范围扩散与集中度").getByText("原范围")).toBeVisible();
});
