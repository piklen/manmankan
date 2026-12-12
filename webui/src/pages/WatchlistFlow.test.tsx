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
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import { api, type TrendSearchRow } from "../api/client";
import { bars } from "../test/lab.fixtures";

const date = "2026-10-28";
const gap = {
  symbol: "000001",
  name: "测试甲",
  industry: null,
  added_at: date,
};
const stock = {
  symbol: "600000",
  name: "测试乙",
  industry: "测试行业",
  added_at: date,
};
const quote: TrendSearchRow = {
  symbol: stock.symbol,
  name: stock.name,
  industry: stock.industry,
  date,
  close: 12.8,
  change_pct: 1.5,
  returns: { 5: -2, 20: 3, 60: null },
  positions: { 30: 70 },
  source: "fixture",
  values: {},
  lower_bounds: [],
  gap_dates: [],
  sparkline: [],
};

function mount() {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(api, "watchlist").mockResolvedValue([gap]);
  vi.spyOn(api, "searchTrends").mockImplementation(async (query) => {
    const codes = query.codes ?? [];
    const rows = codes.includes(stock.symbol) ? [quote] : [];
    const missing = codes.includes(gap.symbol)
      ? [{ ...gap, reason: "截止日缺行情" }]
      : [];
    return {
      query,
      as_of: date,
      rows,
      scope_codes: codes,
      missing_rows: missing,
      industries: [],
      warnings: [],
      common_data_count: rows.length,
      coverage: {
        total: codes.length,
        evaluated: rows.length,
        matched: rows.length,
        missing: missing.length,
        excluded_st: 0,
        self_matches_excluded: 0,
      },
    };
  });
  vi.spyOn(api, "trendEvidence").mockImplementation(async (query) => ({
    query,
    as_of: date,
    row: quote,
    bars,
    conditions: [],
    reference_bars: [],
    warnings: [],
  }));
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, staleTime: Infinity } },
        })
      }
    >
      <MemoryRouter initialEntries={["/watchlist"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("combobox", { name: "搜索股票" });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("opens the keyboard selection, keeps missing rows visible and removes only the confirmed stock", async () => {
  vi.spyOn(api, "searchStocks").mockResolvedValue([gap, stock]);
  const add = vi.spyOn(api, "addWatchlist").mockResolvedValue([gap, stock]);
  const remove = vi.spyOn(api, "removeWatchlist").mockResolvedValue([gap]);
  const input = mount();
  fireEvent.keyDown(document, { key: "/" });
  expect(input).toHaveFocus();
  fireEvent.change(input, { target: { value: "测试" } });
  const option = await screen.findByRole("option", { name: /测试乙/ });
  option.scrollIntoView = vi.fn();
  fireEvent.keyDown(input, { key: "ArrowDown" });
  expect(option).toHaveAttribute("aria-selected", "true");
  fireEvent.keyDown(input, { key: "Enter" });
  await screen.findByRole("heading", { name: stock.name });
  expect(
    await screen.findByRole("img", { name: /测试乙 日K与成交量/ }),
  ).toBeVisible();
  expect(add).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "加入自选" }));
  await screen.findByRole("button", { name: "移出自选", pressed: true });
  expect(add).toHaveBeenCalledWith(stock.symbol);
  fireEvent.click(screen.getByRole("link", { name: "我的自选" }));
  await screen.findByText("截止日缺行情");
  const current = within(screen.getByRole("row", { name: /测试乙/ }));
  expect(current.getByText("12.8")).toBeVisible();
  expect(current.getByText("+1.5%")).toBeVisible();
  expect(current.getByText("—")).toBeVisible();
  expect(current.getByRole("link")).toHaveAttribute(
    "href",
    "/stock/600000?date=" + date,
  );
  expect(api.searchTrends).toHaveBeenLastCalledWith(
    expect.objectContaining({
      universe: "codes",
      codes: [gap.symbol, stock.symbol],
      conditions: [],
    }),
  );
  vi.spyOn(window, "confirm")
    .mockReturnValueOnce(false)
    .mockReturnValueOnce(true);
  const button = current.getByRole("button", { name: "移出自选 600000" });
  fireEvent.click(button);
  expect(remove).not.toHaveBeenCalled();
  fireEvent.click(button);
  await waitFor(() =>
    expect(
      screen.queryByRole("row", { name: /测试乙/ }),
    ).not.toBeInTheDocument(),
  );
  expect(remove).toHaveBeenCalledWith(stock.symbol);
  expect(screen.getByRole("row", { name: /测试甲/ })).toHaveTextContent(
    "截止日缺行情",
  );
});

it("opens a six-digit code without a name match and explains missing history", async () => {
  vi.spyOn(api, "searchStocks").mockResolvedValue([]);
  const input = mount();
  fireEvent.change(input, { target: { value: gap.symbol } });
  fireEvent.keyDown(input, { key: "Enter" });
  await screen.findByRole("heading", { name: gap.name });
  expect(screen.getByRole("heading", { name: "截止日缺行情" })).toBeVisible();
  expect(api.trendEvidence).not.toHaveBeenCalled();
});
