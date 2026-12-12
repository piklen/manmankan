import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  api,
  type TrendSearchQuery,
  type TrendComparisonRow,
  type TrendSearchResult,
  type TrendSearchRow,
} from "../api/client";
import { bars, evidenceFixture, resultFixture } from "../test/lab.fixtures";

const row: TrendSearchRow = {
  symbol: "600000",
  name: "测试股票甲",
  industry: "测试行业",
  date: "2026-10-28",
  close: 12.8,
  change_pct: -1,
  values: { down_days: 5, up_days: 0, previous_up_days: 3 },
  lower_bounds: [],
  positions: { "30": 35, "60": 50, "180": 20 },
  returns: { "5": -3, "20": 8, "60": -2 },
  current_segment: {
    direction: "down",
    days: 5,
    bound: "exact",
    start_date: "2026-10-24",
    base_date: "2026-10-23",
    return_pct: -3,
  },
  source: "test-fixture",
  gap_dates: [],
  sparkline: bars.slice(-20).map(({ date, close }) => ({ date, close })),
};
function searchResult(query: TrendSearchQuery): TrendSearchResult {
  return {
    query,
    as_of: query.as_of ?? "2026-10-28",
    coverage: {
      total: 3,
      evaluated: 2,
      matched: 1,
      missing: 1,
      excluded_st: 0,
      self_matches_excluded: 0,
    },
    common_data_date: "2026-10-28",
    common_data_count: 3,
    rows: [row],
    missing_rows: [
      { symbol: "000002", name: "测试缺口", reason: "截止日缺行情" },
    ],
    scope_codes: ["600000", "000001", "000002"],
    industries: [{ name: "测试行业", total: 3 }],
    warnings: [],
  };
}
function mount(discoveryQuery?: TrendSearchQuery) {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: { retry: false, staleTime: Infinity },
            mutations: { retry: false },
          },
        })
      }
    >
      <MemoryRouter
        initialEntries={[{ pathname: "/explore", state: { discoveryQuery } }]}
      >
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function runDown() {
  fireEvent.click(screen.getByRole("button", { name: "连续下跌" }));
  enter("条件 1 数值", "5");
  fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
}
beforeEach(() => {
  sessionStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(api, "savedTrends").mockResolvedValue([]);
  vi.spyOn(api, "studyCatalog").mockResolvedValue([]);
  vi.spyOn(api, "studies").mockResolvedValue([]);
  vi.spyOn(api, "trendEvidence").mockImplementation(async (query) => ({
    query,
    as_of: "2026-10-28",
    row,
    bars: bars.map((bar) => ({ ...bar, change_pct: -1, body_pct: 0.5 })),
    conditions: (query.conditions ?? []).map((condition) => ({
      condition,
      actual: 5,
      bound: "exact",
      matched: true,
    })),
    reference_bars: [],
    reference_source: null,
    warnings: [],
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

describe("explicit current trend screening and optional historical research", () => {
  it("keeps both moving-average windows distinct in screening, evidence, saving and study", async () => {
    const values = { "ma_spread_pct.5.10": 2.45, "ma_spread_pct.5.20": 4.78 };
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [{ ...row, values }],
      }));
    const save = vi
      .spyOn(api, "saveTrend")
      .mockImplementation(async (title, query) => ({
        id: "saved-averages",
        title,
        query,
      }));
    const run = vi
      .spyOn(api, "runStudy")
      .mockImplementation(async (query) => resultFixture(query));
    vi.spyOn(api, "studyEvidence").mockImplementation(async (_, __, date) =>
      evidenceFixture(date, run.mock.calls.at(-1)![0]),
    );
    vi.mocked(api.trendEvidence).mockImplementation(async (query) => ({
      query,
      as_of: row.date,
      row: { ...row, values },
      warnings: [],
      bars: bars.map((bar) => ({ ...bar, change_pct: -1, body_pct: 0.5 })),
      conditions: [
        {
          condition: query.conditions![0]!,
          actual: 2.45,
          bound: "exact",
          matched: true,
        },
      ],
    }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: "均线" }));
    fireEvent.click(screen.getByRole("button", { name: "两条均线差" }));
    enter("条件 1 观察窗口", "5");
    enter("条件 1 数值", "0");
    enter("条件 1 第二均线", "5");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    expect(screen.getByText("两条均线的周期不能相同。")).toBeVisible();
    enter("条件 1 第二均线", "10");
    enter("添加展示列", "ma_spread_pct");
    enter("展示列 1 观察窗口", "5");
    enter("展示列 1 第二均线", "20");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    expect(await screen.findByText("2.45%")).toBeVisible();
    expect(screen.getByText("4.78%")).toBeVisible();
    expect(search.mock.calls[0]![0].conditions).toEqual([
      {
        field: "ma_spread_pct",
        window: 5,
        secondary: 10,
        operator: "gte",
        value: 0,
      },
    ]);
    fireEvent.click(
      screen.getByRole("button", { name: "查看 测试股票甲 600000" }),
    );
    const detail = await screen.findByRole("region", { name: "展示列数值" });
    expect(within(detail).getByText("5日均线相对20日均线差")).toBeVisible();
    expect(within(detail).getByText("4.78%")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "保存筛选" }));
    enter("筛选名称", "均线对照");
    fireEvent.click(screen.getByRole("button", { name: "确认保存" }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("均线对照", search.mock.calls[0]![0]),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "核对历史 / 保存研究" }),
    );
    expect(screen.getByLabelText("条件 1 第二均线")).toHaveValue(10);
    enter("条件 1 第二均线", "30");
    fireEvent.click(screen.getByRole("button", { name: "核对历史并保存" }));
    await waitFor(() => expect(run).toHaveBeenCalledOnce());
    expect(run.mock.calls[0]![0].conditions[0]).toMatchObject({
      window: 5,
      secondary: 30,
    });
  }, 15_000);

  it("downloads the full original result including rows hidden by paging and local search", async () => {
    const rows = Array.from({ length: 11 }, (_, i) => ({
      ...row,
      symbol: String(600000 + i),
    }));
    const result = searchResult({
      universe: "all",
      exclude_st: false,
      swing_reversal_pct: 5,
    });
    result.rows = rows;
    result.scope_codes = [...rows.map((item) => item.symbol), "000002"];
    result.coverage = {
      ...result.coverage,
      matched: 11,
      evaluated: 11,
      total: 12,
    };
    vi.spyOn(api, "searchTrends").mockResolvedValue(result);
    mount();
    fireEvent.click(screen.getByRole("button", { name: "浏览当前范围" }));
    await screen.findByText("含原范围 12 只代码");
    enter("搜索筛选结果", "600000");
    expect(
      screen.queryByRole("button", { name: /查看 .* 600010/ }),
    ).not.toBeInTheDocument();
    let downloaded: Blob | undefined;
    vi.stubGlobal(
      "URL",
      class extends URL {
        static createObjectURL(value: Blob) {
          downloaded = value;
          return "blob:result";
        }
        static revokeObjectURL = vi.fn();
      },
    );
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    vi.useFakeTimers();
    try {
      fireEvent.click(screen.getByRole("button", { name: "下载结果" }));
      expect(click.mock.instances[0]).toHaveProperty(
        "download",
        "trend-2026-10-28.json",
      );
      vi.advanceTimersByTime(1000);
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:result");
    } finally {
      vi.useRealTimers();
    }
    const text = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(downloaded!);
    });
    expect(JSON.parse(text)).toEqual(result);
  });

  it("checks result files locally, imports just the validated matches and date, and restores an unsubmitted draft", async () => {
    const search = vi.spyOn(api, "searchTrends");
    const recheck = vi
      .spyOn(api, "recheckTrend")
      .mockRejectedValueOnce(new Error("前次结果没有命中股票"))
      .mockResolvedValueOnce({
        universe: "codes",
        codes: ["600000"],
        exclude_st: false,
        swing_reversal_pct: 5,
        as_of: "2026-10-28",
      });
    mount();
    fireEvent.click(screen.getByRole("button", { name: "连续上涨" }));
    enter("条件 1 数值", "3");
    enter("添加展示列", "turnover_rate");
    const upload = (text: string, size = text.length) =>
      fireEvent.change(screen.getByLabelText("选择筛选结果文件"), {
        target: { files: [{ size, text: async () => text }] },
      });
    upload("{}", 64 * 1024 * 1024 + 1);
    await screen.findByText(/文件超过 64 MiB/);
    upload("invalid");
    await screen.findByText(/无法读取 JSON/);
    upload("[]");
    await screen.findByText(/不能直接导入代码列表/);
    expect(recheck).not.toHaveBeenCalled();
    upload("{}");
    await screen.findByText(/前次结果没有命中股票/);
    expect(screen.getByLabelText("条件 1 数值")).toHaveValue(3);
    const source = searchResult({
      universe: "all",
      exclude_st: false,
      swing_reversal_pct: 5,
    });
    upload(JSON.stringify(source));
    await screen.findByText(/已在本机导入 2026-10-28 命中的 1 只/);
    expect(recheck).toHaveBeenLastCalledWith(source);
    expect(screen.getByLabelText("股票代码")).toHaveValue("600000");
    expect(screen.getByLabelText("截止日期")).toHaveValue("2026-10-28");
    expect(screen.queryByLabelText("条件 1 数值")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /移除展示列/ }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "返回上次筛选" }));
    expect(screen.getByLabelText("条件 1 数值")).toHaveValue(3);
    expect(screen.getByRole("button", { name: /移除展示列/ })).toBeVisible();
    expect(search).not.toHaveBeenCalled();
  });

  it("keeps market and turnover display columns independent of membership and pins the full board for history", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [
          {
            ...row,
            values: {
              market_cap_yi: 132,
              turnover_rate: 1.2,
              "turnover_mean_pct.5": 1.6,
              "turnover_sum_pct.5": null,
            },
          },
        ],
      }));
    mount();
    fireEvent.click(screen.getByText("范围与日期"));
    fireEvent.click(screen.getByRole("button", { name: "主板" }));
    fireEvent.click(screen.getByRole("button", { name: "创业板" }));
    fireEvent.click(screen.getByRole("button", { name: "市值与换手" }));
    fireEvent.click(screen.getByRole("button", { name: "总市值" }));
    enter("条件 1 数值", "100");
    enter("添加展示列", "turnover_rate");
    enter("添加展示列", "turnover_mean_pct");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("展示列 2 观察窗口", "5");
    enter("添加展示列", "turnover_sum_pct");
    enter("展示列 3 观察窗口", "5");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    expect(await screen.findByText("132亿元")).toBeVisible();
    expect(screen.getByText("1.6%")).toBeVisible();
    expect(screen.getByText("无法确认")).toBeVisible();
    expect(screen.getByText(/部分展示列缺值/)).toBeVisible();
    expect(search.mock.calls[0]![0]).toMatchObject({
      boards: ["main", "chinext"],
      conditions: [
        { field: "market_cap_yi", operator: "gte", value: 100, window: null },
      ],
      columns: [
        { field: "turnover_rate", window: null },
        { field: "turnover_mean_pct", window: 5 },
        { field: "turnover_sum_pct", window: 5 },
      ],
    });
    fireEvent.click(
      screen.getByRole("button", { name: "核对历史 / 保存研究" }),
    );
    expect(screen.getByLabelText("股票代码")).toHaveValue(
      "600000, 000001, 000002",
    );
  });

  it("narrows to every match, including those hidden by search, and returns to the original result", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [row, { ...row, symbol: "000001" }],
      }));
    mount();
    runDown();
    await screen.findByRole("button", { name: "查看 测试股票甲 600000" });
    enter("搜索筛选结果", "600000");
    expect(
      screen.queryByRole("button", { name: "查看 测试股票甲 000001" }),
    ).not.toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "复筛全部 2 只命中股" }),
    );
    expect(screen.getByLabelText("股票代码")).toHaveValue("000001, 600000");
    expect(screen.getByLabelText("截止日期")).toHaveValue("2026-10-28");
    expect(screen.queryByLabelText("条件 1 数值")).not.toBeInTheDocument();
    expect(search).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByText("范围与日期"));
    enter("截止日期", "2026-10-29");
    fireEvent.click(screen.getByRole("button", { name: "浏览当前范围" }));
    await screen.findByText("数据日 2026-10-29");
    expect(search.mock.calls[1]![0]).toMatchObject({
      as_of: "2026-10-29",
      universe: "codes",
      codes: ["000001", "600000"],
      conditions: [],
    });
    fireEvent.click(screen.getByRole("button", { name: "返回上次筛选" }));
    expect(await screen.findByText("数据日 2026-10-28")).toBeVisible();
    expect(screen.getByLabelText("条件 1 数值")).toHaveValue(5);
    expect(search).toHaveBeenCalledTimes(2);
  });

  it("syncs only on request, preserves the actual date and retries screening only after success", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => searchResult(query));
    const sync = vi
      .spyOn(api, "syncTrend")
      .mockRejectedValueOnce(new Error("来源暂时不可用"))
      .mockResolvedValueOnce({
        as_of: "2026-10-28",
        sessions: 2,
        existing: 1,
        fetched: 1,
      });
    mount();
    runDown();
    const refill = await screen.findByRole("button", {
      name: "补齐行情并重筛",
    });
    expect(sync).not.toHaveBeenCalled();
    fireEvent.click(refill);
    await screen.findByText(/来源暂时不可用/);
    expect(search).toHaveBeenCalledOnce();
    fireEvent.click(refill);
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
    expect(sync).toHaveBeenCalledTimes(2);
    expect(sync.mock.calls[0]![0]).toEqual({
      ...search.mock.calls[0]![0],
      as_of: "2026-10-28",
    });
    expect(search.mock.calls[1]![0]).toEqual(sync.mock.calls[0]![0]);
  });

  it("browses an explicit scope without filters, sorts facts locally and restores code order", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [
          { ...row, symbol: "000003", change_pct: 2 },
          { ...row, symbol: "000001", change_pct: null },
          { ...row, symbol: "000002", change_pct: -5 },
        ],
      }));
    mount();
    fireEvent.click(screen.getByText("范围与日期"));
    enter("筛选范围", "codes");
    expect(screen.getByRole("button", { name: "浏览当前范围" })).toBeDisabled();
    enter("股票代码", "000001,000002,000003");
    fireEvent.click(screen.getByRole("button", { name: "浏览当前范围" }));
    await screen.findByRole("columnheader", { name: "当日涨跌幅" });
    expect(search).toHaveBeenCalledWith(
      expect.objectContaining({
        universe: "codes",
        codes: ["000001", "000002", "000003"],
        conditions: [],
      }),
    );
    const first = () =>
      screen.getAllByRole("button", { name: /^查看 测试股票甲/ })[0];
    expect(first()).toHaveAccessibleName(/000001/);
    const sort = screen.getByRole("button", { name: "当日涨跌幅" });
    fireEvent.click(sort);
    expect(first()).toHaveAccessibleName(/000003/);
    fireEvent.click(sort);
    expect(first()).toHaveAccessibleName(/000002/);
    fireEvent.click(sort);
    expect(first()).toHaveAccessibleName(/000001/);
    expect(screen.queryByText(/条件已修改/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /保存研究/ }),
    ).not.toBeInTheDocument();
    expect(search).toHaveBeenCalledOnce();
    fireEvent.click(first()!);
    expect(
      await screen.findByRole("link", { name: "打开个股页" }),
    ).toHaveAttribute("href", "/stock/000001?date=2026-10-28");
  });

  it("clears rules while preserving the selected industry and requires explicit action before browsing", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => searchResult(query));
    mount();
    fireEvent.click(screen.getByText("范围与日期"));
    enter("筛选行业", "银行");
    fireEvent.click(screen.getByRole("button", { name: "先跌后涨" }));
    fireEvent.click(screen.getByRole("button", { name: "清空条件" }));
    expect(screen.queryByLabelText("条件 1 数值")).not.toBeInTheDocument();
    expect(search).not.toHaveBeenCalled();
    expect(screen.getByLabelText("筛选行业")).toHaveValue("银行");
    fireEvent.click(screen.getByRole("button", { name: "浏览当前范围" }));
    await waitFor(() =>
      expect(search).toHaveBeenCalledWith(
        expect.objectContaining({ industries: ["银行"], conditions: [] }),
      ),
    );
  });

  it("keeps literal day comparisons from an experiment, including zero, when editing and running again", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => searchResult(query));
    const query: TrendSearchQuery = {
      universe: "codes",
      codes: ["600000"],
      as_of: "2026-10-28",
      compare_to: "2026-10-27",
      exclude_st: false,
      swing_reversal_pct: 4,
      conditions: [
        { field: "up_days", operator: "eq", value: 0, window: null },
        { field: "down_days", operator: "gt", value: 0, window: null },
        { field: "down_days", operator: "lte", value: 3, window: null },
        { field: "bull_days", operator: "lte", value: 2, window: null },
      ],
    };
    mount(query);
    await screen.findByRole("button", { name: "查看 测试股票甲 600000" });
    expect(screen.getByLabelText("条件 2 比较关系")).toHaveValue("gt");
    expect(screen.queryByText(/该方向须已持续/)).not.toBeInTheDocument();
    expect(screen.queryByText(/条件已修改/)).not.toBeInTheDocument();
    enter("条件 3 数值", "5");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
    expect(search.mock.calls[1]![0]).toMatchObject({
      ...query,
      conditions: query.conditions!.map((item, index) =>
        index === 2 ? { ...item, value: 5 } : item,
      ),
    });
  });

  it("passes explicit rules, scope and comparison date into the editor without running a screen", async () => {
    const search = vi.spyOn(api, "searchTrends");
    mount();
    fireEvent.click(screen.getByText("范围与日期"));
    enter("截止日期", "2026-10-28");
    enter("两日对比", "date");
    enter("对照日期", "2026-10-27");
    enter("筛选行业", "银行");
    fireEvent.click(screen.getByRole("button", { name: "主板" }));
    fireEvent.click(screen.getByRole("button", { name: "连续上涨" }));
    expect(screen.getByRole("button", { name: "对照条件" })).toBeDisabled();
    enter("条件 1 数值", "5");
    enter("条件 1 比较关系", "lte");
    fireEvent.click(screen.getByRole("button", { name: "对照条件" }));
    expect(
      await screen.findByRole("heading", { name: "条件对照" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("条件 1 数值")).toHaveValue(0);
    expect(screen.getByLabelText("条件 2 数值")).toHaveValue(5);
    expect(screen.getByLabelText("对照日期")).toHaveValue("2026-10-27");
    expect(screen.getByLabelText("筛选行业")).toHaveValue("银行");
    fireEvent.click(screen.getByText("范围与日期"));
    expect(screen.getByRole("button", { name: "主板" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(search).not.toHaveBeenCalled();
  });

  it("keeps day counts blank, makes at-most directional, and only saves/researches after explicit actions", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => searchResult(query));
    const run = vi
      .spyOn(api, "runStudy")
      .mockImplementation(async (query) => resultFixture(query));
    vi.spyOn(api, "studyEvidence").mockImplementation(async (_, __, date) =>
      evidenceFixture(date, run.mock.calls.at(-1)![0]),
    );
    const save = vi
      .spyOn(api, "saveTrend")
      .mockImplementation(async (title, query) => ({
        id: "saved-1",
        title,
        query,
      }));
    const rerun = vi
      .spyOn(api, "rerunStudy")
      .mockImplementation(async () => resultFixture(run.mock.calls[0]![0]));
    mount();
    expect(search).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "连续下跌" }));
    expect(screen.getByLabelText("条件 1 数值")).toHaveValue(null);
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("条件 1 数值", "5");
    enter("条件 1 比较关系", "lte");
    fireEvent.click(screen.getByText("范围与日期"));
    enter("筛选行业", "测试行业");
    expect(screen.getByText("该方向须已持续：1–5 天。")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await screen.findByRole("button", { name: "查看 测试股票甲 600000" });
    expect(search.mock.calls[0]![0].conditions).toEqual([
      { field: "down_days", operator: "gt", value: 0, window: null },
      { field: "down_days", operator: "lte", value: 5, window: null },
    ]);
    expect(run).not.toHaveBeenCalled();
    expect(save).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "保存筛选" }));
    enter("筛选名称", "我的连跌观察");
    fireEvent.click(screen.getByRole("button", { name: "确认保存" }));
    await waitFor(() => expect(save).toHaveBeenCalledOnce());
    expect(save.mock.calls[0]![1].as_of).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "核对历史 / 保存研究" }),
    );
    expect(run).not.toHaveBeenCalled();
    expect(screen.getByLabelText("股票代码")).toHaveValue(
      "600000, 000001, 000002",
    );
    fireEvent.click(screen.getByRole("button", { name: "核对历史并保存" }));
    await screen.findByRole("heading", { name: "历史样本" });
    expect(run).toHaveBeenCalledOnce();
    expect(run.mock.calls[0]![0].codes).toEqual(["600000", "000001", "000002"]);
    expect(
      screen.getByRole("button", { name: /研究条件（2）/ }),
    ).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(screen.getByRole("button", { name: "更新至最近收盘" }));
    await waitFor(() => expect(rerun).toHaveBeenCalledWith("study-test", true));
    fireEvent.click(screen.getByRole("link", { name: "趋势筛选" }));
    await screen.findByRole("button", { name: "查看 测试股票甲 600000" });
    expect(search).toHaveBeenCalledOnce();
  });

  it("retains both adjacent stages and validates interval counts without adding a hidden strategy", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => searchResult(query));
    mount();
    fireEvent.click(screen.getByRole("button", { name: "先跌后涨" }));
    enter("条件 1 数值", "4");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("条件 2 数值", "2");
    enter("条件 2 比较关系", "eq");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await screen.findByRole("button", { name: "查看 测试股票甲 600000" });
    expect(search.mock.calls[0]![0].conditions).toEqual([
      { field: "previous_down_days", operator: "gte", value: 4, window: null },
      { field: "up_days", operator: "eq", value: 2, window: null },
    ]);
    fireEvent.click(screen.getByRole("button", { name: "添加指标" }));
    fireEvent.click(screen.getByRole("button", { name: "区间上涨天数" }));
    enter("条件 3 观察窗口", "5");
    enter("条件 3 数值", "6");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("条件 3 字段", "falling_days");
    enter("条件 3 观察窗口", "5");
    enter("条件 3 数值", "0");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
    expect(search.mock.calls[1]![0].conditions).toEqual([
      ...search.mock.calls[0]![0].conditions!,
      { field: "falling_days", operator: "gte", value: 0, window: 5 },
    ]);
  });

  it("finds strength metrics, preserves the scope as typed and shows actual values beside each stock", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [{ ...row, values: { "trend_efficiency.20": 0.63 } }],
      }));
    mount();
    enter("查找指标", "效率");
    expect(
      screen.queryByRole("button", { name: "连续上涨" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "趋势效率" }));
    enter("条件 1 观察窗口", "20");
    enter("条件 1 数值", "0.5");
    fireEvent.click(screen.getByText("范围与日期"));
    enter("筛选行业", "银行、");
    expect(screen.getByLabelText("筛选行业")).toHaveValue("银行、");
    enter("筛选行业", "银行、医药");
    expect(search).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await screen.findByRole("columnheader", { name: "20日趋势效率" });
    const stockRow = screen
      .getByRole("button", { name: "查看 测试股票甲 600000" })
      .closest("tr")!;
    expect(within(stockRow).getByText("0.63")).toBeInTheDocument();
    expect(search.mock.calls[0]![0].industries).toEqual(["银行", "医药"]);
  });

  it("uses independently entered price windows and only excludes marked names when selected", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [
          {
            ...row,
            values: {
              "min_segment_return_pct.20": 2.4,
              "return_ex_top2_pct.5": 1.3,
            },
          },
        ],
      }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: "趋势持续性" }));
    fireEvent.click(screen.getByRole("button", { name: "三段中最低涨跌幅" }));
    enter("条件 1 观察窗口", "20");
    enter("条件 1 数值", "0");
    fireEvent.click(screen.getByRole("button", { name: "添加指标" }));
    fireEvent.click(screen.getByRole("button", { name: "趋势持续性" }));
    fireEvent.click(
      screen.getByRole("button", { name: "去掉最大两日后的涨跌幅" }),
    );
    enter("条件 2 观察窗口", "2");
    enter("条件 2 数值", "0");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("条件 2 观察窗口", "5");
    fireEvent.click(screen.getByText("范围与日期"));
    const exclude = screen.getByRole("checkbox", { name: /排除当前简称/ });
    expect(exclude).not.toBeChecked();
    fireEvent.click(exclude);
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await screen.findByRole("columnheader", { name: "20日三段中最低涨跌幅" });
    expect(search.mock.calls[0]![0]).toMatchObject({
      exclude_st: true,
      conditions: [
        { field: "min_segment_return_pct", window: 20, value: 0 },
        { field: "return_ex_top2_pct", window: 5, value: 0 },
      ],
    });
  });

  it("keeps a requested missing day and lets the user choose the local date; old results stay inert while loading", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementationOnce(async (query) => ({
        ...searchResult(query),
        as_of: "2026-11-02",
        rows: [],
        coverage: {
          total: 3,
          evaluated: 0,
          matched: 0,
          missing: 3,
          excluded_st: 0,
          self_matches_excluded: 0,
        },
      }))
      .mockImplementationOnce(() => new Promise(() => {}));
    mount();
    runDown();
    expect(screen.getByRole("button", { name: "添加指标" })).toBeDisabled();
    expect(
      screen.getByText("正在读取日线并核对当前条件，不计算历史样本。"),
    ).toBeInTheDocument();
    await screen.findByRole("button", { name: "查看这一天" });
    expect(
      screen.getByRole("heading", { name: "这个截止日暂无可判断的行情" }),
    ).toBeInTheDocument();
    expect(search.mock.calls[0]![0].as_of).toBeNull();
    expect(screen.getByText("数据日 2026-11-02")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "查看这一天" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
    expect(search.mock.calls[1]![0].as_of).toBe("2026-10-28");
    expect(document.querySelector(".screen-result-body")).toHaveAttribute(
      "inert",
    );
    expect(
      screen.queryByText("条件已修改，点击开始筛选后更新结果。"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("数据日 2026-11-02")).toBeInTheDocument();
  });

  it("waits for a stock choice, retains explicit selection, and makes short and long segments readable", async () => {
    const longBars = Array.from({ length: 80 }, (_, index) => ({
      ...bars[0]!,
      date: new Date(Date.UTC(2026, 7, 10 + index)).toISOString().slice(0, 10),
      close: 12 + index / 100,
      change_pct: -1,
      body_pct: 0.5,
    }));
    const ordered = Array.from({ length: 12 }, (_, index) => ({
      ...row,
      symbol: String(index + 1).padStart(6, "0"),
      name: `测试对象${index + 1}`,
      current_segment:
        index === 10
          ? {
              ...row.current_segment!,
              days: 70,
              start_date: longBars[10]!.date,
            }
          : row.current_segment,
    }));
    let dataSource = "test-fixture";
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [...ordered]
          .reverse()
          .map((item) => ({ ...item, source: dataSource })),
      }));
    vi.mocked(api.trendEvidence).mockImplementation(async (query, symbol) => ({
      query,
      as_of: row.date,
      row: {
        ...ordered.find((item) => item.symbol === symbol)!,
        source: dataSource,
      },
      bars: longBars,
      conditions: [],
      reference_bars: [],
      reference_source: null,
      warnings: [],
    }));
    mount();
    runDown();
    const first = await screen.findByRole("button", {
      name: "查看 测试对象1 000001",
    });
    expect(api.trendEvidence).not.toHaveBeenCalled();
    fireEvent.click(first);
    await waitFor(() => expect(first.closest("tr")).toHaveClass("selected"));
    expect(
      await screen.findByRole("button", { name: "本段附近" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText(
        `${longBars[50]!.date} — ${longBars[79]!.date} · 30 个交易日`,
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "完整窗口" }));
    expect(
      screen.getByText(
        `${longBars[0]!.date} — ${longBars[79]!.date} · 80 个交易日`,
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    fireEvent.click(
      screen.getByRole("button", { name: "查看 测试对象11 000011" }),
    );
    await screen.findByText(
      `${longBars[2]!.date} — ${longBars[79]!.date} · 78 个交易日`,
    );
    dataSource = "test-refreshed";
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
    await screen.findByText(/来源：test-refreshed ·/);
    await waitFor(() =>
      expect(
        screen
          .getByRole("button", { name: "查看 测试对象11 000011" })
          .closest("tr"),
      ).toHaveClass("selected"),
    );
    enter("搜索筛选结果", "000001");
    expect(
      screen.getByText("详情保留：测试对象11 000011（不在当前显示范围）"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "定位此行" }));
    expect(
      screen
        .getByRole("button", { name: "查看 测试对象11 000011" })
        .closest("tr"),
    ).toHaveClass("selected");
    enter("条件 1 数值", "6");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(3));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "开始筛选" })).toBeEnabled(),
    );
    dataSource = "test-refreshed-again";
    enter("条件 1 数值", "5");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(4));
    await screen.findByText(/来源：test-refreshed-again ·/);
  }, 15_000);

  it("shares results with map and shape searches without running historical research", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => searchResult(query));
    const run = vi.spyOn(api, "runStudy");
    mount();
    runDown();
    fireEvent.click(
      await screen.findByRole("button", { name: "查看 测试股票甲 600000" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "地图" }));
    enter("横轴位置", "30");
    enter("纵轴涨跌", "5");
    expect(search).toHaveBeenCalledOnce();
    expect(
      screen.getByRole("img", { name: /横轴30日位置，纵轴5日涨跌/ }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "输入框选范围" }));
    for (const [label, value] of [
      ["位置下限", "0"],
      ["位置上限", "60"],
      ["涨跌下限", "-10"],
      ["涨跌上限", "10"],
    ])
      enter(label!, value!);
    fireEvent.click(screen.getByRole("button", { name: "应用范围" }));
    fireEvent.click(screen.getByRole("button", { name: "把框选加入筛选条件" }));
    expect(search).toHaveBeenCalledOnce();
    expect(screen.getByLabelText("条件 2 数值")).toHaveValue(0);
    fireEvent.click(screen.getByRole("button", { name: /按这段形态查找/ }));
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    expect(screen.getByLabelText("参照股票")).toHaveValue("600000");
    enter("条件 6 观察窗口", "20");
    enter("条件 6 数值", "2.5");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
    expect(search.mock.calls[1]![0].reference).toEqual({
      symbol: "600000",
      as_of: "2026-10-28",
    });
    expect(search.mock.calls[1]![0].conditions).toHaveLength(6);
    expect(search.mock.calls[1]![0].conditions).toContainEqual({
      field: "shape_distance",
      operator: "lte",
      value: 2.5,
      window: 20,
    });
    expect(run).not.toHaveBeenCalled();
  });

  it("preserves explicit comparison settings and exposes both dates for exited and uncertain rows", async () => {
    const currentDate = "2026-10-28",
      previousDate = "2026-10-27";
    const query: TrendSearchQuery = {
      exclude_st: false,
      swing_reversal_pct: 5,
      universe: "all",
      as_of: currentDate,
      compare_to: "previous_session",
      conditions: [{ field: "down_days", operator: "gte", value: 5 }],
    };
    const snapshot = (actual: number | null, close: number | null) => ({
      matched: actual == null ? null : actual >= 5,
      close,
      conditions: [
        {
          condition: query.conditions![0]!,
          actual,
          matched: actual == null ? null : actual >= 5,
          bound: "exact" as const,
        },
      ],
      reason: actual == null ? "当前日缺少行情" : null,
    });
    const changes: TrendComparisonRow[] = [
      {
        symbol: "600000",
        name: row.name,
        status: "entered",
        previous: snapshot(4, 13),
        current: snapshot(5, 12.8),
      },
      {
        symbol: "000001",
        name: "测试退出",
        status: "exited",
        previous: snapshot(5, 10),
        current: snapshot(0, 10.2),
      },
      {
        symbol: "000002",
        name: "测试未知",
        status: "uncertain",
        previous: snapshot(5, 8),
        current: snapshot(null, null),
      },
      {
        symbol: "000003",
        name: "测试旧日缺口",
        status: "uncertain",
        previous: { ...snapshot(null, 9), reason: "对照日条件缺行情" },
        current: { ...snapshot(0, 9.2), reason: "当前不满足" },
      },
    ];
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (input) => ({
        ...searchResult(input),
        coverage: {
          total: 4,
          evaluated: 3,
          matched: 1,
          missing: 1,
          excluded_st: 0,
          self_matches_excluded: 0,
        },
        scope_codes: ["600000", "000001", "000002", "000003"],
        comparison: {
          as_of: previousDate,
          coverage: {
            comparable: 2,
            entered: 1,
            continued: 0,
            exited: 1,
            unchanged: 0,
            uncertain: 2,
            excluded: 0,
          },
          rows: changes,
          excluded_rows: [],
        },
      }));
    vi.mocked(api.savedTrends).mockResolvedValue([
      { id: "saved-comparison", title: "每日变化", query },
    ]);
    const save = vi
      .spyOn(api, "saveTrend")
      .mockImplementation(async (title, input) => ({
        id: "saved-copy",
        title,
        query: input,
      }));
    const run = vi.spyOn(api, "runStudy");
    vi.mocked(api.trendEvidence).mockImplementation(
      async (input, symbol, at) => {
        const selected = changes.find((item) => item.symbol === symbol)!;
        const actualDate = at ?? currentDate;
        const fact =
          actualDate === previousDate ? selected.previous : selected.current;
        if (fact.close == null)
          throw new Error("当前日缺少行情，选择对照日可查看已有证据");
        return {
          query: input,
          as_of: actualDate,
          row: {
            ...row,
            symbol,
            name: selected.name,
            date: actualDate,
            close: fact.close,
          },
          bars: bars.filter((bar) => bar.date <= actualDate),
          conditions: fact.conditions ?? [],
          reference_bars: [],
          warnings: [],
        };
      },
    );
    mount();
    fireEvent.click(screen.getByText("范围与日期"));
    expect(screen.getByLabelText("两日对比")).toHaveValue("none");
    fireEvent.click(screen.getByRole("button", { name: "连续下跌" }));
    enter("条件 1 数值", "5");
    enter("两日对比", "date");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("截止日期", currentDate);
    enter("对照日期", currentDate);
    expect(
      screen.getByText("对照日期必须早于当前截止日期。"),
    ).toBeInTheDocument();
    expect(search).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /已存筛选/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /每日变化.*2026-10-28/ }),
    );
    expect(screen.getByLabelText("两日对比")).toHaveValue("previous_session");
    expect(search).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "保存筛选" }));
    enter("筛选名称", "每日变化副本");
    fireEvent.click(screen.getByRole("button", { name: "确认保存" }));
    await waitFor(() => expect(save).toHaveBeenCalledOnce());
    expect(save.mock.calls[0]![1].compare_to).toBe("previous_session");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    await screen.findByRole("button", { name: /新出现\s*1/ });
    expect(search.mock.calls[0]![0].compare_to).toBe("previous_session");
    fireEvent.click(screen.getByRole("button", { name: /已退出\s*1/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: "查看变化 测试退出 000001" }),
    );
    await screen.findByRole("heading", { name: /000001\s*测试退出/ });
    expect(
      screen.getByRole("heading", { name: "为什么已退出" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: `对照日 ${previousDate}` }),
    );
    await waitFor(() =>
      expect(api.trendEvidence).toHaveBeenLastCalledWith(
        expect.objectContaining({
          as_of: currentDate,
          compare_to: "previous_session",
        }),
        "000001",
        previousDate,
      ),
    );
    expect(screen.getByRole("link", { name: "打开个股页" })).toHaveAttribute(
      "href",
      `/stock/000001?date=${previousDate}`,
    );
    fireEvent.click(screen.getByRole("button", { name: "返回筛选结果" }));
    fireEvent.click(screen.getByRole("button", { name: /无法确认\s*2/ }));
    expect(screen.getByText("对照日：对照日条件缺行情")).toBeInTheDocument();
    fireEvent.click(
      await screen.findByRole("button", { name: "查看变化 测试未知 000002" }),
    );
    await screen.findByRole("heading", { name: /000002\s*测试未知/ });
    expect(
      screen.getByRole("button", { name: `对照日 ${previousDate}` }),
    ).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(
      screen.getByRole("button", { name: `当前日 ${currentDate}` }),
    );
    expect(
      await screen.findByText("当前日缺少行情 · 可切换另一日期核对已有证据。"),
    ).toBeInTheDocument();
    expect(api.trendEvidence).not.toHaveBeenCalledWith(
      expect.anything(),
      "000002",
      currentDate,
    );
    fireEvent.click(
      screen.getByRole("button", { name: `对照日 ${previousDate}` }),
    );
    expect(
      screen.getByRole("img", {
        name: /测试未知 日K与成交量，事件日 2026-10-27/,
      }),
    ).toBeInTheDocument();
    expect(run).not.toHaveBeenCalled();
  });

  it("screens explicit swing structure with adjustable scale and preserves causal evidence into history", async () => {
    const search = vi
      .spyOn(api, "searchTrends")
      .mockImplementation(async (query) => ({
        ...searchResult(query),
        rows: [
          {
            ...row,
            values: { "swing_structure.20": 1, "swing_direction.20": -1 },
          },
        ],
      }));
    const save = vi
      .spyOn(api, "saveTrend")
      .mockImplementation(async (title, query) => ({
        id: "swings",
        title,
        query,
      }));
    vi.mocked(api.savedTrends).mockImplementation(async () =>
      save.mock.calls.length
        ? [
            {
              id: "swings",
              title: save.mock.calls[0]![0],
              query: save.mock.calls[0]![1],
            },
          ]
        : [],
    );
    const run = vi
      .spyOn(api, "runStudy")
      .mockImplementation(async (query) => resultFixture(query));
    vi.spyOn(api, "studyEvidence").mockImplementation(async (_, __, date) =>
      evidenceFixture(date, run.mock.calls.at(-1)![0]),
    );
    vi.mocked(api.trendEvidence).mockImplementation(async (query) => ({
      query,
      as_of: "2026-10-28",
      row: { ...row, close: 10.8 },
      bars: bars.map((bar, index) =>
        index === bars.length - 1 ? { ...bar, close: 10.8, low: 10.7 } : bar,
      ),
      conditions: (query.conditions ?? []).map((condition) => ({
        condition,
        actual: condition.value,
        bound: "exact",
        matched: true,
      })),
      warnings: [],
      swings: [
        {
          window: 20,
          reversal_pct: query.swing_reversal_pct,
          structure: 1,
          direction: -1,
          structure_broken: true,
          reason: null,
          pivots: [
            {
              date: "2026-10-10",
              price: 10,
              kind: "low",
              confirmed_at: "2026-10-11",
            },
            {
              date: "2026-10-14",
              price: 12,
              kind: "high",
              confirmed_at: "2026-10-15",
            },
            {
              date: "2026-10-18",
              price: 11,
              kind: "low",
              confirmed_at: "2026-10-19",
            },
            {
              date: "2026-10-23",
              price: 13,
              kind: "high",
              confirmed_at: "2026-10-24",
            },
          ],
          current: {
            start_date: "2026-10-23",
            start_price: 13,
            start_confirmed: true,
            extreme_date: "2026-10-28",
            extreme_price: 10.8,
            direction: "down",
            return_pct: -16.923,
            days: 5,
          },
        },
      ],
    }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: "波段与形态" }));
    fireEvent.click(screen.getByRole("button", { name: "波段结构" }));
    expect(screen.getByLabelText("条件 1 波段状态")).toHaveValue("");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("条件 1 观察窗口", "20");
    enter("条件 1 波段状态", "1");
    enter("转折确认幅度", "0");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeDisabled();
    enter("转折确认幅度", "3");
    fireEvent.click(screen.getByRole("button", { name: "添加指标" }));
    fireEvent.click(screen.getByRole("button", { name: "波段与形态" }));
    fireEvent.click(screen.getByRole("button", { name: "当前波段方向" }));
    enter("条件 2 观察窗口", "20");
    enter("条件 2 波段状态", "-1");
    fireEvent.click(screen.getByRole("button", { name: "开始筛选" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "查看 测试股票甲 600000" }),
    );
    await screen.findByRole("heading", {
      name: "已确认上升结构 · 已越过最近波谷",
    });
    expect(search.mock.calls[0]![0]).toMatchObject({
      swing_reversal_pct: 3,
      conditions: [
        { field: "swing_structure", operator: "eq", value: 1, window: 20 },
        { field: "swing_direction", operator: "eq", value: -1, window: 20 },
      ],
    });
    expect(
      within(screen.getByRole("region", { name: "波段结构证据" })).getByText(
        "2026-10-24",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/当前收盘已越过最近确认波谷/)).toBeInTheDocument();
    expect(run).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "保存筛选" }));
    enter("筛选名称", "波段结构核对");
    fireEvent.click(screen.getByRole("button", { name: "确认保存" }));
    await waitFor(() => expect(save).toHaveBeenCalledOnce());
    expect(save.mock.calls[0]![1].swing_reversal_pct).toBe(3);
    fireEvent.click(screen.getByRole("button", { name: "添加指标" }));
    fireEvent.click(screen.getByRole("button", { name: "价格与成交" }));
    fireEvent.click(screen.getByRole("button", { name: "阳线与阴线数量差" }));
    enter("条件 3 观察窗口", "15");
    enter("条件 3 比较关系", "gt");
    enter("条件 3 数值", "0");
    expect(screen.getByRole("button", { name: "开始筛选" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: /已存筛选/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /^波段结构核对/ }),
    );
    expect(screen.getByLabelText("转折确认幅度")).toHaveValue(3);
    expect(screen.getByLabelText("条件 1 波段状态")).toHaveValue("1");
    fireEvent.click(
      screen.getByRole("button", { name: "核对历史 / 保存研究" }),
    );
    expect(screen.getByLabelText("转折确认幅度")).toHaveValue(3);
    expect(screen.getByLabelText("条件 1 波段状态")).toHaveValue("1");
    fireEvent.click(screen.getByRole("button", { name: "核对历史并保存" }));
    await waitFor(() => expect(run).toHaveBeenCalledOnce());
    expect(run.mock.calls[0]![0].swing_reversal_pct).toBe(3);
  }, 15_000);
});
