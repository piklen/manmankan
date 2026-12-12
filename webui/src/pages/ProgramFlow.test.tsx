import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../App";
import { api, type ProgramResult, type ResearchProgram } from "../api/client";
import * as downloads from "../lib/download";

const example: ResearchProgram = {
  title: "比较成交量",
  universe: "codes",
  codes: ["000001", "000002"],
  as_of: "2026-10-28",
  lookback_days: 12,
  sample_policy: "every",
  detail_limit: 1,
  exclude_st: false,
  swing_reversal_pct: 8,
  metrics: { vol: { field: "volume_mean_ratio", window: 2, secondary: 4 } },
  rules: { above: "vol > 1" },
  event: "above",
  paths: { windows: [3] },
};

function result(program: ResearchProgram): ProgramResult {
  const rate = { count: 1, denominator: 1, ratio_pct: 100, median_days: 1, mean_days: 1 };
  const stock = {
    symbol: "000001",
    name: "测试甲",
    industry: "测试行业",
    values: { vol: 1.19, above: true },
    peer_counts: {},
    close: 11,
    paths: [],
  };
  return {
    program,
    as_of: "2026-10-28",
    first_date: "2026-10-13",
    scope_codes: ["000001", "000002"],
    warnings: [],
    truncated: true,
    coverage: {
      total: 2,
      evaluated: 2,
      matched: 1,
      missing: 0,
      excluded_st: 0,
      historical_total: 24,
      historical_evaluated: 22,
      historical_matched: 2,
      events: 2,
    },
    current: [{ ...stock, date: "2026-10-28" }],
    events: [
      {
        ...stock,
        date: "2026-10-28",
        paths: [{ window: 3, status: "pending", observed_days: 0, repeat_known: false }],
      },
    ],
    summaries: [
      {
        window: 3,
        total: 2,
        complete: 1,
        pending: 1,
        missing: 0,
        positive: 1,
        positive_ratio_pct: 100,
        mean_return_pct: 1.75,
        median_return_pct: 1.75,
        mean_high_pct: 2.5,
        mean_low_pct: -1.5,
        drawdown: null,
        rise: null,
        fall: null,
        first_below: rate,
        recovery: rate,
        repeat: rate,
      },
    ],
  };
}
function mount(path = "/studies/program") {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.spyOn(api, "programExamples").mockResolvedValue([
    {
      id: "pullback",
      title: "看量能",
      description: "前后两段比较",
      program: { ...example, rules: { breakout: "vol > 1", pullback: "vol < 1" }, event: "" },
    },
    {
      id: "peers",
      title: "看同行",
      description: "行业中位数与范围百分位",
      program: {
        ...example,
        title: "同行比较",
        rules: { rank: "scope_percentile(vol)", spread: "industry_excess(vol)" },
        event: "",
      },
    },
    {
      id: "index",
      title: "看指数",
      description: "沪深 300 对照",
      program: {
        ...example,
        benchmark: "000300.SH",
        rules: { spread: "vol - index_return(5)" },
        event: "",
      },
    },
  ]);
  vi.spyOn(api, "savedTrends").mockResolvedValue([]);
  vi.spyOn(api, "studyCatalog").mockResolvedValue([]);
  vi.spyOn(api, "observations").mockResolvedValue([]);
  vi.spyOn(api, "studies").mockResolvedValue([]);
  vi.spyOn(api, "validateProgram").mockImplementation(async (value) => value as ResearchProgram);
  vi.spyOn(api, "runProgram").mockImplementation(async ({ program }) => result(program));
  vi.spyOn(downloads, "downloadJson").mockImplementation(() => {});
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  sessionStorage.clear();
});

it("starts blank, requires an explicit parameter and keeps examples separate from manual edits", async () => {
  mount();
  const pullback = await screen.findByRole("button", { name: /看量能/ });
  const event = screen.getByLabelText("事件条件");
  const run = screen.getByRole("button", { name: "运行程序" });
  const download = screen.getByRole("button", { name: "下载程序" });
  expect(pullback).toHaveAttribute("aria-pressed", "false");
  expect(event).toHaveValue("");
  expect(run).toBeDisabled();
  expect(download).toBeDisabled();
  expect(screen.queryByText("近2日 / 前4日均量比")).toBeNull();
  fireEvent.click(pullback);
  const days = "此前多少个交易日内出现突破";
  expect(screen.getByLabelText(days)).toHaveValue(null);
  expect(run).toBeDisabled();
  enter(days, "7");
  expect(event).toHaveValue("then(breakout, pullback, 7)");
  expect(run).toBeEnabled();
  expect(download).toBeEnabled();
  for (const invalid of ["0", "361", "2.5"]) {
    enter(days, invalid);
    expect(screen.getByRole("alert")).toHaveTextContent("1–360");
    expect(event).toHaveValue("");
    expect(run).toBeDisabled();
    expect(download).toBeDisabled();
  }
  enter(days, "10");
  click(/看同行/);
  expect(event).toHaveValue("");
  expect(screen.getByLabelText("最低百分位")).toHaveValue(null);
  enter("最低百分位", "101");
  expect(run).toBeDisabled();
  enter("最低百分位", "79.5");
  expect(event).toHaveValue("rank >= 79.5 and spread > 0");
  click(/看指数/);
  const spread = "相对指数上穿幅度（百分点）";
  expect(screen.getByLabelText(spread)).toHaveValue(null);
  expect(event).toHaveValue("");
  enter(spread, "-0.7");
  expect(event).toHaveValue("cross_above(spread, -0.7)");
  enter(spread, "0");
  expect(event).toHaveValue("cross_above(spread, 0)");
  enter("事件条件", "close > open");
  expect(screen.queryByLabelText(spread)).toBeNull();
  expect(screen.getByText("收盘价 > 开盘价")).toBeVisible();
  click("新建空白");
  expect(event).toHaveValue("");
  expect(run).toBeDisabled();
  expect(download).toBeDisabled();
  expect(api.runProgram).not.toHaveBeenCalled();
  expect(api.validateProgram).not.toHaveBeenCalled();
});

it("accepts pasted JSON on a blank page and detaches applied programs from templates", async () => {
  mount();
  const pullback = await screen.findByRole("button", { name: /看量能/ });
  for (const fromTemplate of [false, true]) {
    if (fromTemplate) fireEvent.click(pullback);
    fireEvent.click(screen.getByText("编辑程序 JSON"));
    const input = screen.getByLabelText("程序 JSON");
    expect(input).toHaveValue("");
    expect(input).toBeEnabled();
    enter("程序 JSON", JSON.stringify(example));
    click("校验并应用");
    await screen.findByText(/校验通过/);
    expect(screen.getByLabelText("事件条件")).toHaveValue("above");
    expect(pullback).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByLabelText("此前多少个交易日内出现突破")).toBeNull();
  }
  expect(api.validateProgram).toHaveBeenCalledTimes(2);
  expect(api.runProgram).not.toHaveBeenCalled();
});

it("separates current and historical results and keeps the evidence open after navigation", async () => {
  mount("/explore");
  fireEvent.click(screen.getByRole("link", { name: "研究程序" }));
  fireEvent.click(await screen.findByRole("button", { name: /看量能/ }));
  expect(screen.getByText("近2日 / 前4日均量比")).toBeVisible();
  expect(screen.getByLabelText("程序 JSON")).not.toBeVisible();
  enter("此前多少个交易日内出现突破", "7");
  fireEvent.click(screen.getByText("范围与日期"));
  click("主板");
  click("编辑指标与公式");
  enter("指标 1 前期", "1");
  expect(screen.getByRole("button", { name: "运行程序" })).toBeDisabled();
  enter("指标 1 前期", "7");
  enter("步骤 1 公式", "vol > 1.1");
  click("校验程序");
  await screen.findByText(/校验通过/);
  expect(api.runProgram).not.toHaveBeenCalled();
  click("运行程序");
  await screen.findByRole("table", { name: "截止日命中名单" });
  expect(vi.mocked(api.runProgram).mock.calls[0]![0]).toEqual({
    program: expect.objectContaining({
      swing_reversal_pct: 8,
      boards: ["main"],
      rules: { breakout: "vol > 1.1", pullback: "vol < 1" },
      event: "then(breakout, pullback, 7)",
      metrics: { vol: { field: "volume_mean_ratio", window: 2, secondary: 7 } },
    }),
    sync: false,
  });
  click(/历史事件/);
  expect(screen.getByText(/仅返回最近 1 条历史明细/)).toBeVisible();
  expect(within(screen.getByRole("table", { name: "各窗口表现" })).getByText("1 / 2")).toBeVisible();
  click(/查看 测试甲/);
  const proof = within(screen.getByRole("region", { name: "逐股证据" }));
  expect(proof.getByText("1.19倍")).toBeVisible();
  expect(proof.getByText(/未到期 · 已观察 0 日/)).toBeVisible();
  expect(proof.getByRole("link", { name: "查看当日日线" })).toHaveAttribute(
    "href",
    "/stock/000001?date=2026-10-28",
  );
  fireEvent.click(screen.getByRole("link", { name: "我的研究" }));
  fireEvent.click(screen.getByRole("link", { name: "研究程序" }));
  await screen.findByRole("region", { name: "逐股证据" });
  expect(api.runProgram).toHaveBeenCalledOnce();
  click("下载结果");
  expect(downloads.downloadJson).toHaveBeenCalledWith(
    expect.objectContaining({ truncated: true }),
    "program-result-2026-10-28.json",
  );
}, 15_000);

it("validates a local file and explicit JSON changes without running or silently syncing", async () => {
  mount();
  const file = await screen.findByLabelText("选择研究程序");
  const imported = { ...example, title: "导入的程序", swing_reversal_pct: 6 };
  fireEvent.change(file, { target: { files: [{ text: async () => JSON.stringify(imported) }] } });
  await screen.findByDisplayValue(imported.title);
  expect(api.validateProgram).toHaveBeenCalledWith(imported);
  fireEvent.click(screen.getByText("编辑程序 JSON"));
  enter("程序 JSON", "{");
  click("校验并应用");
  await screen.findByText(/JSON 格式有误/);
  expect(screen.getByRole("button", { name: "运行程序" })).toBeDisabled();
  expect(api.validateProgram).toHaveBeenCalledOnce();
  enter("程序 JSON", JSON.stringify({ ...imported, title: "新名称" }));
  click("校验并应用");
  await screen.findByDisplayValue("新名称");
  click("下载程序");
  expect(downloads.downloadJson).toHaveBeenCalledWith(
    expect.objectContaining({
      swing_reversal_pct: 6,
      title: "新名称",
    }),
    "program.json",
  );
  expect(api.runProgram).not.toHaveBeenCalled();
  fireEvent.click(screen.getByLabelText("本次联网补齐缺失行情"));
  click("运行程序");
  await waitFor(() => expect(api.runProgram).toHaveBeenCalledOnce());
  expect(vi.mocked(api.runProgram).mock.calls[0]![0].sync).toBe(true);
});
