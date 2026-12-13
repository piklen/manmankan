import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import type { ProgramResult, ProgramRow } from "../api/client";
import { ProgramResults, type ProgramView } from "./ProgramResults";

const stock: ProgramRow = {
  symbol: "000001", name: "样本甲", industry: "行业甲", close: 10, date: "2026-05-06",
  paths: [], peer_counts: {},
  values: { 财务: 3.2, 早盘: 1.03, 周线: 8.5, 参与度: 54 },
};
const observation = {
  window: 3, complete: 3, pending: 1, missing: 1, mean_return_pct: 1.3, positive_ratio_pct: 33.33,
  train_count: 1, train_mean_pct: 2.2, validation_count: 1, validation_mean_pct: -0.6, crossing: 1,
  net_count: 2, mean_net_pct: 0.44, train_net_count: 1, train_net_pct: 1.4,
  validation_net_count: 1, validation_net_pct: -0.52,
};
const result: ProgramResult = {
  as_of: stock.date, first_date: "2026-04-24",
  current: [stock],
  events: [{
    ...stock, date: "2026-04-24",
    execution: [
      { exit_at: "close", window: 1, status: "blocked", reason: "t_plus_one" },
      { exit_at: "close", window: 3, status: "complete", entry_date: "2026-04-27", exit_date: "2026-04-29",
        gross_pct: 2.02, net_pct: 1.4, entry_commission: 5, exit_commission: 6 },
    ],
  }],
  coverage: {
    total: 2, evaluated: 2, matched: 1, missing: 0, excluded_st: 0,
    historical_total: 20, historical_evaluated: 18, historical_matched: 5, events: 5,
  },
  program: {
    title: "样本核对", sample_policy: "every", universe: "all", event: "财务 > 门槛",
    detail_limit: 1, detail_offset: 0, exclude_st: false, swing_reversal_pct: 5, lookback_days: 10,
    market: { 参与度: { field: "advance_pct", window: 1 } },
    inputs: {
      财务: { kind: "finance", field: "roe" },
      早盘: { kind: "minute", field: "return_pct", start: "09:30", end: "10:30", freq: 5 },
      周线: { kind: "period", field: "close", period: "week", window: 1 },
    },
    historical_scope: {},
    execution: {
      exit_at: "close", shares: 100, max_participation_pct: 1, commission_bps: 2, min_commission: 5,
      slippage_bps: 3, stamp_tax_bps: 5, transfer_bps: 0,
    },
    sweep: { axes: { 门槛: [2, 3] }, validation_start: "2026-04-30" },
    paths: { windows: [1, 3] },
  },
  warnings: [], truncated: true, summaries: [], scope_codes: ["000001", "000002"],
  scope_daily: { "2026-04-30": 1, "2026-05-06": 2 },
  market: [
    { date: "2026-04-30", valid_stocks: 100, values: { 参与度: null } },
    { date: "2026-05-06", valid_stocks: 150, values: { 参与度: 54 } },
  ],
  sweep: {
    validation_start: "2026-04-30",
    trials: [2, 3].map((n, i) => ({
      parameters: { 门槛: n }, evaluated: 2, matched: 1, events: 5,
      added_events: i, removed_events: i,
      windows: [{ ...observation, window: 1, mean_return_pct: 1.8 }, observation],
    })),
    sensitivity: [{
      parameter: "门槛", window: 3, pairs: 1, mean_abs_change_pp: 0, max_abs_change_pp: 0,
      validation_pairs: 1, validation_mean_abs_change_pp: 0,
    }],
  },
  execution: [{
    window: 3, total: 5, complete: 2, blocked: 1, missing: 1, pending: 1,
    blocked_reasons: { entry_upper_limit: 1 }, missing_reasons: { exit_suspension: 1 },
    mean_gross_pct: 0.63, mean_cost_pct: 0.19, mean_net_pct: 0.44, positive_ratio_pct: 50,
  }],
};

function Report() {
  const [view, set] = useState<ProgramView>();
  return <MemoryRouter><ProgramResults result={result} view={view} onView={set} /></MemoryRouter>;
}

afterEach(cleanup);
const click = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const table = (name: string) => screen.getByRole("table", { name });

it("参数基准、时间验证与敏感性跟随同一窗口", () => {
  render(<Report />);
  expect(screen.getByText(/第 1 组参数/)).toHaveTextContent("门槛 = 2");
  click(/参数实验/);
  expect(table("参数组合对照")).toHaveTextContent("1.8%");
  fireEvent.change(screen.getByLabelText("实验窗口"), { target: { value: "1" } });
  const rows = table("参数组合对照");
  expect(rows).toHaveTextContent("新增 1 · 减少 1");
  expect(rows).toHaveTextContent("跨界事件");
  expect(rows).toHaveTextContent("-0.52%");
  expect(table("参数敏感性")).toHaveTextContent("0 个百分点");
  expect(screen.queryByText("暂无历史事件")).toBeNull();
});

it("按交易日查看历史覆盖和市场环境，区分受阻、资料缺失和实际费用", () => {
  render(<Report />);
  click(/市场与范围/);
  const context = table("逐日范围与市场数值");
  expect(context).toHaveTextContent("+1");
  expect(context).toHaveTextContent("54%");
  expect(context).toHaveTextContent("未知");
  click(/成交模拟/);
  const simulated = table("各窗口模拟成交");
  expect(simulated).toHaveTextContent("次日开盘涨停");
  expect(simulated).toHaveTextContent("期末缺停复牌记录");
  expect(simulated).toHaveTextContent("0.44%");
  click(/历史事件/);
  click(/查看 样本甲/);
  const proof = within(screen.getByRole("region", { name: "逐股证据" }));
  expect(proof.getByText(/09:30–10:30/)).toHaveTextContent("5 分钟柱");
  expect(proof.getByText("净资产收益率（%）")).toBeInTheDocument();
  expect(proof.getByText("前 1 周 · 收盘价")).toBeInTheDocument();
  expect(table("模拟路径证据")).toHaveTextContent("同日往返受 T+1 限制");
  expect(table("模拟路径证据")).toHaveTextContent("5 / 6");
});
