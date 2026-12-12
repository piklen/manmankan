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
  detail_offset: 0,
  exclude_st: false,
  swing_reversal_pct: 8,
  metrics: { vol: { field: "volume_mean_ratio", window: 2, secondary: 4 } },
  rules: { above: "vol > 1" },
  event: "above",
  paths: { windows: [3] },
};

function result(program: ResearchProgram): ProgramResult {
  const distribution = {
    count: 1,
    mean_pct: 0.5,
    median_pct: 0.5,
    p10_pct: 0.5,
    p90_pct: 0.5,
    positive_ratio_pct: 100,
  };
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
        return_p10_pct: 1.75,
        return_p90_pct: 1.75,
        gap: distribution,
        next_open: distribution,
        max_drawdown: {
          ...distribution,
          mean_pct: -0.5,
          median_pct: -0.5,
          p10_pct: -0.5,
          p90_pct: -0.5,
          positive_ratio_pct: 0,
        },
        excess: distribution,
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
  click("切换示例");
  click(/看同行/);
  expect(event).toHaveValue("");
  expect(screen.getByLabelText("最低百分位")).toHaveValue(null);
  enter("最低百分位", "101");
  expect(run).toBeDisabled();
  enter("最低百分位", "79.5");
  expect(event).toHaveValue("rank >= 79.5 and spread > 0");
  click("切换示例");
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
  await screen.findByRole("button", { name: /看量能/ });
  for (const fromTemplate of [false, true]) {
    if (fromTemplate) click(/看量能/);
    fireEvent.click(screen.getByText("编辑程序 JSON"));
    const input = screen.getByLabelText("程序 JSON");
    expect(input).toHaveValue("");
    expect(input).toBeEnabled();
    enter("程序 JSON", JSON.stringify(example));
    click("校验并应用");
    await screen.findByText(/校验通过/);
    expect(screen.getByLabelText("事件条件")).toHaveValue("above");
    if (fromTemplate) click("切换示例");
    expect(screen.getByRole("button", { name: /看量能/ })).toHaveAttribute("aria-pressed", "false");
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
  const file = await screen.findByLabelText("选择程序或完整结果");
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

it("keeps a fixed directory through edits, downloads, imports and replay until explicitly released", async () => {
  const fixed: NonNullable<ResearchProgram["frozen_scope"]> = {
    captured_at: "2026-10-29T14:00:00+08:00",
    selection: { universe: "codes", codes: example.codes, exclude_st: false },
    members: { "000001": ["测试甲", "测试行业"], "000002": ["测试乙", null] },
    excluded_st: 0,
  };
  const freeze = vi.spyOn(api, "freezeProgram").mockImplementation(async (program) => ({
    ...program,
    as_of: "2026-10-28",
    frozen_scope: fixed,
  }));
  mount();
  expect(screen.getByRole("button", { name: "固定范围" })).toBeDisabled();
  fireEvent.click(await screen.findByRole("button", { name: /看量能/ }));
  enter("此前多少个交易日内出现突破", "7");
  fireEvent.click(screen.getByText("范围与日期"));
  enter("截止日期", "");
  click("固定范围");
  await screen.findByText("已固定 2 只");
  expect(freeze.mock.calls[0]![0]).toMatchObject({ codes: example.codes, as_of: null });
  expect(api.runProgram).not.toHaveBeenCalled();
  for (const label of ["筛选范围", "股票代码", "筛选行业", /排除当前简称/]) {
    expect(screen.getByLabelText(label)).toBeDisabled();
  }
  expect(screen.getByRole("button", { name: "主板" })).toBeDisabled();
  expect(screen.getByLabelText("截止日期")).toHaveValue("2026-10-28");
  enter("截止日期", "");
  expect(screen.getByRole("button", { name: "运行程序" })).toBeDisabled();
  enter("截止日期", "2026-10-29");
  fireEvent.click(screen.getByText("编辑程序 JSON"));
  const visible = JSON.parse((screen.getByLabelText("程序 JSON") as HTMLTextAreaElement).value);
  expect(visible).not.toHaveProperty("frozen_scope");
  enter("程序 JSON", JSON.stringify({ ...visible, event: "close > open" }));
  click("校验并应用");
  await screen.findByText(/校验通过/);
  expect(api.validateProgram).toHaveBeenCalledWith(expect.objectContaining({ frozen_scope: fixed }));
  click("下载程序");
  const saved = vi.mocked(downloads.downloadJson).mock.calls[0]![0];
  expect(saved).toMatchObject({ frozen_scope: fixed, as_of: "2026-10-29", event: "close > open" });
  click("新建空白");
  const file = screen.getByLabelText("选择程序或完整结果");
  fireEvent.change(file, { target: { files: [{ text: async () => JSON.stringify(saved) }] } });
  await screen.findByText("已固定 2 只");
  click("运行程序");
  await screen.findByRole("table", { name: "截止日命中名单" });
  expect(vi.mocked(api.runProgram).mock.calls[0]![0].program).toEqual(saved);
  click("编辑程序");
  click("解除固定");
  expect(screen.getByLabelText("股票代码")).toBeEnabled();
  expect(screen.queryByText("已固定 2 只")).toBeNull();
  expect(screen.getByText(/已收起上一次结果/)).toBeVisible();
  click("下载程序");
  expect(vi.mocked(downloads.downloadJson).mock.calls[1]![0]).toMatchObject({ frozen_scope: undefined });
  expect(freeze).toHaveBeenCalledOnce();
}, 15_000);

it("blocks concurrent edits during a freeze and leaves the draft intact on failure", async () => {
  let fail!: (error: Error) => void;
  vi.spyOn(api, "freezeProgram").mockImplementation(
    () => new Promise((_, reject) => { fail = reject; }),
  );
  mount();
  enter("事件条件", "close > open");
  click("固定范围");
  await screen.findByRole("button", { name: "正在固定" });
  expect(screen.getByLabelText("事件条件")).toBeDisabled();
  expect(screen.getByRole("button", { name: "运行程序" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "下载程序" })).toBeDisabled();
  fail(new Error("股票范围为空，无法固定"));
  expect(await screen.findByRole("alert")).toHaveTextContent("股票范围为空");
  expect(screen.getByLabelText("事件条件")).toHaveValue("close > open");
  expect(screen.getByRole("button", { name: "固定范围" })).toBeEnabled();
});

it("lets users set sampling, groups and comparisons, validating the inputs before running", async () => {
  mount();
  fireEvent.click(await screen.findByRole("button", { name: /看量能/ }));
  enter("此前多少个交易日内出现突破", "7");
  fireEvent.click(screen.getByText("路径阈值与明细条数"));
  const run = screen.getByRole("button", { name: "运行程序" });
  enter("跳过明细条数", "-1");
  expect(run).toBeDisabled();
  enter("跳过明细条数", "100");
  fireEvent.click(screen.getByText("对照、分组与逐股核查"));
  fireEvent.click(screen.getByLabelText("对照 breakout"));
  fireEvent.click(screen.getByLabelText("另算所有观察窗口都完整的共同样本"));
  enter("事件后观察（交易日）", "");
  expect(run).toBeDisabled();
  enter("事件后观察（交易日）", "3, 5");
  enter("历史事件分组", "buckets");
  enter("数值分组字段", "vol");
  enter("分界值（从小到大）", "1, 1");
  expect(screen.getByRole("alert")).toHaveTextContent("不能重复");
  expect(run).toBeDisabled();
  enter("分界值（从小到大）", "-1，0，1.25");
  enter("历史入样日期", "2026-02-29");
  expect(screen.getByRole("alert")).toHaveTextContent("有效日期");
  enter("历史入样日期", "2026-10-29");
  expect(screen.getByRole("alert")).toHaveTextContent("不能晚于截止日");
  enter("历史入样日期", "2026-10-20, 2026-10-28");
  enter("截止日核查代码", "001");
  expect(run).toBeDisabled();
  enter("截止日核查代码", "000001，000002");
  expect(run).toBeEnabled();
  expect(api.runProgram).not.toHaveBeenCalled();
  fireEvent.click(run);
  await waitFor(() => expect(api.runProgram).toHaveBeenCalledOnce());
  expect(vi.mocked(api.runProgram).mock.calls[0]![0].program).toMatchObject({
    detail_offset: 100,
    analysis: {
      compare: ["breakout"],
      breakdown: { metric: "vol", cuts: [-1, 0, 1.25] },
      common_windows: true,
      explain: ["000001", "000002"],
      sample_dates: ["2026-10-20", "2026-10-28"],
    },
  });
});

it("checks only local data on request, shows missing sessions and clears stale checks on edits", async () => {
  const check = vi.spyOn(api, "planProgram").mockResolvedValue({
    first_date: "2026-10-13",
    as_of: "2026-10-28",
    sample_days: 12,
    metric_bars: 6,
    formula_history: 2,
    combinations: 1,
    sources: [
      {
        source: "daily+adj_factor",
        first_date: "2026-09-24",
        last_date: "2026-10-28",
        sessions: 19,
        missing_dates: ["2026-10-27"],
      },
      {
        source: "index_daily/000300.SH",
        first_date: "2026-10-09",
        last_date: "2026-10-28",
        sessions: 14,
        missing_dates: [],
      },
    ],
    notes: ["按本机截面检查。"],
  });
  mount();
  expect(screen.getByRole("button", { name: "检查数据" })).toBeDisabled();
  fireEvent.click(await screen.findByRole("button", { name: /看指数/ }));
  enter("相对指数上穿幅度（百分点）", "0");
  fireEvent.click(screen.getByLabelText("本次联网补齐缺失行情"));
  expect(check).not.toHaveBeenCalled();
  click("检查数据");
  const plan = within(await screen.findByRole("region", { name: "本机数据检查" }));
  expect(check).toHaveBeenCalledOnce();
  expect(check.mock.calls[0]![0]).toMatchObject({
    benchmark: "000300.SH",
    event: "cross_above(spread, 0)",
  });
  expect(check.mock.calls[0]![0]).not.toHaveProperty("sync");
  expect(plan.getByText("日线与复权因子")).toBeVisible();
  expect(plan.getByText("指数 000300.SH")).toBeVisible();
  expect(plan.getByText("2026-10-27")).not.toBeVisible();
  fireEvent.click(plan.getByText(/缺 1 日/));
  expect(plan.getByText("2026-10-27")).toBeVisible();
  expect(plan.getByRole("link", { name: "查看数据来源" })).toHaveAttribute("href", "/data");
  enter("相对指数上穿幅度（百分点）", "-1");
  expect(screen.queryByRole("region", { name: "本机数据检查" })).toBeNull();
  expect(api.runProgram).not.toHaveBeenCalled();
  expect(check).toHaveBeenCalledOnce();
});

it("retains imported analysis and shows the right denominators, code checks and benchmark facts", async () => {
  mount();
  const imported: ResearchProgram = {
    ...example,
    paths: { windows: [3, 5] },
    benchmark: "000300.SH",
    detail_offset: 1,
    analysis: {
      only: false,
      timeline: true,
      compare: ["above"],
      breakdown: "industry",
      common_windows: true,
      explain: ["000002", "000003"],
      sample_dates: ["2026-10-20", "2026-10-28"],
    },
  };
  const output = result(imported);
  const first = output.summaries[0]!;
  const second = { ...first, window: 5, median_return_pct: 2.25 };
  output.summaries.push(second);
  output.events[0]!.date = "2026-10-20";
  output.events[0]!.paths = [
    {
      window: 3,
      status: "complete",
      observed_days: 3,
      repeat_known: true,
      next_open_return_pct: 1.4,
      gap_pct: 0.34,
      max_drawdown_pct: -0.51,
      benchmark_return_pct: 1.25,
      return_pct: 1.75,
      excess_pct: 0.5,
    },
  ];
  output.analysis = {
    comparisons: [
      {
        name: "above",
        coverage: output.coverage,
        overlap: 1,
        matched_codes: ["000001"],
        summaries: [first, second],
      },
    ],
    groups: [{ name: "测试行业", events: 2, summaries: [first, second] }],
    common_summaries: [first, second].map((item) => ({ ...item, total: 1, pending: 0 })),
    explanations: [
      {
        symbol: "000002",
        name: "测试乙",
        industry: null,
        close: 9,
        in_scope: true,
        matched: false,
        reason: "条件未满足",
        values: { vol: 0.83, above: false },
      },
      {
        symbol: "000003",
        name: null,
        industry: null,
        close: null,
        in_scope: false,
        matched: null,
        reason: "该代码不在研究范围",
        values: {},
      },
    ],
  };
  vi.mocked(api.runProgram).mockResolvedValue(output);
  fireEvent.click(await screen.findByText("编辑程序 JSON"));
  enter("程序 JSON", JSON.stringify(imported));
  click("校验并应用");
  await screen.findByText(/校验通过/);
  expect(screen.getByLabelText("历史事件分组")).toHaveValue("industry");
  expect(screen.getByLabelText(/逐日变化/)).toBeChecked();
  expect(screen.getByLabelText("对照 above")).toBeChecked();
  expect(screen.getByLabelText("跳过明细条数")).toHaveValue(1);
  click("下载程序");
  expect(downloads.downloadJson).toHaveBeenCalledWith(
    expect.objectContaining({
      detail_offset: 1,
      analysis: imported.analysis,
    }),
    "program.json",
  );
  expect(api.runProgram).not.toHaveBeenCalled();
  click("运行程序");
  fireEvent.click(await screen.findByRole("button", { name: "对照分析" }));
  expect(screen.getByText(/共同完整样本 · 1 \/ 2/)).toBeVisible();
  const groups = within(screen.getByRole("table", { name: "主事件分组" }));
  expect(groups.getByText("2 / 2")).toBeVisible();
  expect(groups.getByText("1 / 2")).toBeVisible();
  enter("对照窗口", "5");
  expect(groups.getByText("2.25%")).toBeVisible();
  click("above");
  expect(screen.getByText("000001")).toBeVisible();
  click("测试行业");
  expect(screen.getByText("测试行业 · 后续路径")).toBeVisible();
  click(/逐股核查/);
  const checks = within(screen.getByRole("table", { name: "截止日逐股核查" }));
  expect(checks.getByText("范围外")).toBeVisible();
  expect(checks.getByText("未命中")).toBeVisible();
  click(/查看 测试乙/);
  const proof = within(screen.getByRole("region", { name: "逐股证据" }));
  expect(proof.getByText("0.83倍")).toBeVisible();
  expect(proof.getByText("不成立")).toBeVisible();
  click(/历史事件/);
  expect(screen.getByText(/已跳过 1 条，返回 1 条历史明细/)).toBeVisible();
  fireEvent.click(screen.getByText(/查看次日开盘/));
  expect(screen.getByRole("table", { name: "路径分布" })).toHaveTextContent("较基准超额");
  click(/查看 测试甲/);
  const path = within(screen.getByRole("region", { name: "逐股证据" }));
  expect(path.getByText("0.5 个百分点")).toBeVisible();
  expect(path.getByText("-0.51%")).toBeVisible();
  expect(path.getByText("1.4%")).toBeVisible();
  click("下载结果");
  expect(downloads.downloadJson).toHaveBeenCalledWith(output, "program-result-2026-10-28.json");
  expect(api.runProgram).toHaveBeenCalledOnce();
}, 15_000);
