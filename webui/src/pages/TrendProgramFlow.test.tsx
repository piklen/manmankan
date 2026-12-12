import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../App";
import { api, type TrendSearchQuery, type ResearchProgram } from "../api/client";
import { programDraft } from "../lib/program";

const query: TrendSearchQuery = {
  universe: "codes", codes: ["000001", "000002"], exclude_st: false, swing_reversal_pct: 5,
  conditions: [{ field: "change_pct", operator: "gt", value: 0 }],
};
const program: ResearchProgram = {
  title: "趋势筛选 · 核对命中", as_of: "2026-12-08", universe: "codes", codes: query.codes,
  exclude_st: false, swing_reversal_pct: 5, lookback_days: 1, sample_policy: "every",
  detail_limit: 200, detail_offset: 0, metrics: { 指标1: { field: "change_pct" } },
  rules: { 条件1_收盘涨跌: "指标1 > 0" }, event: "条件1_收盘涨跌",
};
const audit: ResearchProgram = {
  ...program, title: "趋势筛选 · 核对条件贡献", event: "close > 0",
  analysis: {
    only: true, common_windows: false, timeline: false,
    audit: { rules: ["条件1_收盘涨跌"], pairs: false, detail: "all" },
  },
};

beforeEach(() => {
  sessionStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.spyOn(api, "savedTrends").mockResolvedValue([]);
  vi.spyOn(api, "studyCatalog").mockResolvedValue([]);
  vi.spyOn(api, "programExamples").mockResolvedValue([]);
  vi.spyOn(api, "searchTrends").mockResolvedValue({
    query, as_of: "2026-12-08", common_data_count: 2, industries: [], warnings: [],
    scope_codes: query.codes!, rows: [], missing_rows: [],
    coverage: { total: 2, evaluated: 2, matched: 0, missing: 0, excluded_st: 0, self_matches_excluded: 0 },
  });
  vi.spyOn(api, "trendProgram").mockImplementation(async request => request.mode === "audit" ? audit : program);
  vi.spyOn(api, "runProgram");
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function mount(previous = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  if (previous) client.setQueryData(["program-workspace"], { draft: programDraft({ ...program, title: "原草稿" }) });
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[{ pathname: "/explore", state: { discoveryQuery: query } }]}>
      <App />
    </MemoryRouter>
  </QueryClientProvider>);
  return client;
}

async function click(name: string) {
  fireEvent.click(await screen.findByRole("button", { name }));
}

it("即使零命中也能按实际日期和原始范围载入命中事件，保留编辑机会", async () => {
  mount();
  await click("转为研究程序");
  expect(await screen.findByLabelText("事件条件")).toHaveValue(program.event);
  expect(screen.getByText(/已带入 2026-12-08/)).toHaveTextContent("尚未运行");
  expect(vi.mocked(api.trendProgram).mock.calls[0]?.[0]).toEqual({
    source: { ...query, as_of: "2026-12-08" }, mode: "screen", lookback_days: 1,
  });
  expect(api.runProgram).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "运行程序" })).toBeEnabled();
});

it("有草稿时先保留，明确载入才替换为条件贡献程序", async () => {
  const client = mount(true);
  await click("核对条件贡献");
  expect(await screen.findByLabelText("程序名称")).toHaveValue("原草稿");
  await click("载入筛选条件");
  expect(screen.getByLabelText("程序名称")).toHaveValue(audit.title);
  expect(screen.getByLabelText("事件条件")).toHaveValue("close > 0");
  expect(client.getQueryData(["program-workspace"])).toMatchObject({ draft: { audit: audit.analysis?.audit, only: true } });
  expect(screen.getByRole("button", { name: "运行程序" })).toBeEnabled();
  expect(api.runProgram).not.toHaveBeenCalled();
});

it("保留草稿后清除待载入项", async () => {
  const client = mount(true);
  await click("转为研究程序");
  await click("保留当前草稿");
  expect(screen.queryByRole("button", { name: "载入筛选条件" })).toBeNull();
  expect(screen.getByLabelText("程序名称")).toHaveValue("原草稿");
  expect(client.getQueryData(["program-workspace"])).toMatchObject({ incoming: undefined });
});

it("不支持等价转换时留在原页面，草稿修改后须重新筛选", async () => {
  vi.mocked(api.trendProgram).mockRejectedValue(new Error("无法等价转换"));
  mount();
  await click("核对条件贡献");
  expect(await screen.findByText("无法等价转换")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("条件 1 数值"), { target: { value: "5" } });
  expect(screen.getByRole("button", { name: "转为研究程序" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "核对条件贡献" })).toBeDisabled();
});
