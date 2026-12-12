import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import { api, type FollowResult } from "../api/client";
import * as downloads from "../lib/download";

const source = { event_date: "2026-10-20", codes: ["000001", "000002"] };
const rate = { count: 0, denominator: 1, ratio_pct: 0, median_days: null, mean_days: null };
const distribution = (value: number) => ({
  count: 1,
  mean_pct: value,
  median_pct: value,
  p10_pct: value,
  p90_pct: value,
  positive_ratio_pct: value > 0 ? 100 : 0,
});
const output: FollowResult = {
  ...source,
  as_of: "2026-10-28",
  benchmark: "ETF:510300.SH",
  windows: [3],
  coverage: { total: 2, evaluated: 1, missing: 1 },
  warnings: [],
  summaries: [
    {
      window: 3,
      total: 1,
      complete: 1,
      pending: 0,
      missing: 0,
      positive: 1,
      positive_ratio_pct: 100,
      mean_return_pct: 1,
      median_return_pct: 1,
      return_p10_pct: 1,
      return_p90_pct: 1,
      mean_high_pct: 2,
      mean_low_pct: -1,
      excess: distribution(0.8),
      gap: distribution(0.4),
      next_open: distribution(0.6),
      max_drawdown: distribution(-0.2),
      drawdown: null,
      rise: null,
      fall: null,
      first_below: rate,
      recovery: { ...rate, denominator: 0, ratio_pct: null },
    },
  ],
  rows: [
    {
      symbol: "000001",
      name: "测试成员",
      close: 10,
      industry: null,
      paths: [
        {
          window: 3,
          status: "complete",
          observed_days: 3,
          return_pct: 1,
          next_open_return_pct: 0.6,
          max_drawdown_pct: -0.2,
          benchmark_return_pct: 0.2,
          excess_pct: 0.8,
          gap_pct: 0.4,
        },
      ],
    },
    {
      symbol: "000002",
      name: null,
      close: null,
      industry: null,
      paths: [],
      reason: "事件日缺少有效行情",
    },
  ],
};

function mount() {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.spyOn(api, "observations").mockResolvedValue([]);
  vi.spyOn(api, "studies").mockResolvedValue([]);
  vi.spyOn(api, "programSource").mockResolvedValue(source);
  vi.spyOn(api, "followMatches").mockResolvedValue(output);
  vi.spyOn(downloads, "downloadJson").mockImplementation(() => {});
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/studies"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("link", { name: "追踪原名单" }));
}
function upload(value: unknown, size = 1000) {
  fireEvent.change(screen.getByLabelText("原结果文件"), {
    target: { files: [{ name: "result.json", size, text: async () => JSON.stringify(value) }] },
  });
}
function enter(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("requires an experiment group and an explicit run, retaining missing members but no repeat condition", async () => {
  mount();
  const original = { variants: [{ name: "甲组" }, { name: "乙组" }] };
  upload(original);
  await screen.findByLabelText("追踪分组");
  const run = screen.getByRole("button", { name: "运行追踪" });
  expect(run).toBeDisabled();
  expect(api.programSource).not.toHaveBeenCalled();
  enter("追踪分组", "乙组");
  await screen.findByText(/固定 2 只股票/);
  expect(api.programSource).toHaveBeenCalledWith({ result: original, group: "乙组" });
  expect(api.followMatches).not.toHaveBeenCalled();
  enter("观察截止日", "2026-10-19");
  expect(run).toBeDisabled();
  enter("观察截止日", "2026-10-28");
  enter("观察窗口（交易日）", "121");
  expect(run).toBeDisabled();
  enter("观察窗口（交易日）", "3");
  enter("基准指数或 ETF（可选）", "ETF:510300");
  expect(run).toBeDisabled();
  enter("基准指数或 ETF（可选）", "ETF:510300.SH");
  fireEvent.click(run);
  const result = within(await screen.findByRole("region", { name: "原名单追踪结果" }));
  expect(vi.mocked(api.followMatches).mock.calls[0]![0]).toEqual({
    request: { ...source, as_of: "2026-10-28", windows: [3], benchmark: "ETF:510300.SH" },
    sync: false,
  });
  expect(result.getByText(/可核对 1 \/ 2 只/)).toBeVisible();
  expect(result.getByText("事件日缺少有效行情")).toBeVisible();
  fireEvent.click(result.getByText("查看触发次数、占比和耗时"));
  expect(result.queryByText(/再次满足/)).toBeNull();
  fireEvent.click(result.getByRole("button", { name: /测试成员/ }));
  const paths = within(result.getByRole("region", { name: "原成员路径" }));
  expect(paths.getByText("0.6%")).toBeVisible();
  expect(paths.getByText("-0.2%")).toBeVisible();
  expect(paths.getByText("0.8 个百分点")).toBeVisible();
  expect(paths.queryByText(/再次满足/)).toBeNull();
  enter("查找原成员", "测试成员");
  fireEvent.click(result.getByRole("button", { name: "下载结果" }));
  expect(downloads.downloadJson).toHaveBeenCalledWith(output, "follow-2026-10-20-2026-10-28.json");
  expect(api.followMatches).toHaveBeenCalledOnce();
});

it("导入逐日结果后可以改用指定日的退出名单，切换对照组清除日期选择", async () => {
  mount();
  const previous = {
    analysis: {
      comparisons: [{ name: "其他条件" }],
      timeline: [{ date: source.event_date, codes: { exited: source.codes } }],
    },
  };
  upload(previous);
  await screen.findByLabelText("名单日期");
  enter("名单日期", source.event_date);
  await screen.findByLabelText("名单变化");
  enter("名单变化", "exited");
  await waitFor(() => expect(api.programSource).toHaveBeenLastCalledWith({
    result: previous, from_day: source.event_date, from_change: "exited",
  }));
  await screen.findByText(/固定 2 只股票/);
  enter("追踪分组", "其他条件");
  await waitFor(() => expect(api.programSource).toHaveBeenLastCalledWith({
    result: previous, group: "其他条件",
  }));
  expect(screen.queryByLabelText("名单日期")).toBeNull();
  expect(api.followMatches).not.toHaveBeenCalled();
});

it("lets the user switch from an empty main event to a comparison, and resets sync on a new file", async () => {
  mount();
  vi.mocked(api.programSource).mockRejectedValueOnce(new Error("主事件没有命中股票"));
  const previous = { analysis: { comparisons: [{ name: "子条件" }] } };
  upload(previous);
  await screen.findByText("主事件没有命中股票");
  expect(api.programSource).toHaveBeenCalledWith({ result: previous, group: null });
  enter("追踪分组", "子条件");
  await screen.findByText(/固定 2 只股票/);
  expect(api.programSource).toHaveBeenLastCalledWith({ result: previous, group: "子条件" });
  fireEvent.click(screen.getByLabelText("本次联网补齐缺失行情"));
  fireEvent.click(screen.getByRole("button", { name: "运行追踪" }));
  await screen.findByRole("region", { name: "原名单追踪结果" });
  expect(vi.mocked(api.followMatches).mock.calls[0]![0]).toEqual({
    request: expect.objectContaining(source),
    sync: true,
  });
  const trend = { matched_codes: ["000001"] };
  upload(trend);
  await waitFor(() => expect(api.programSource).toHaveBeenLastCalledWith({ result: trend, group: null }));
  expect(screen.queryByLabelText("追踪分组")).toBeNull();
  expect(screen.queryByRole("region", { name: "原名单追踪结果" })).toBeNull();
  expect(screen.getByLabelText("本次联网补齐缺失行情")).not.toBeChecked();
  upload({}, 64 * 1024 * 1024 + 1);
  await screen.findByText(/文件超过 64 MiB/);
  upload(["000001"]);
  await screen.findByText(/不能直接传入代码列表/);
  expect(api.programSource).toHaveBeenCalledTimes(3);
  expect(api.followMatches).toHaveBeenCalledOnce();
  expect(screen.getByRole("button", { name: "运行追踪" })).toBeDisabled();
});
