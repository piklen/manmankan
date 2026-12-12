import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import {
  api,
  type ExperimentRequest,
  type ExperimentResult,
  type StudyCondition,
} from "../api/client";

const rule: StudyCondition = {
  field: "up_days",
  operator: "gt",
  value: 1.5,
  window: null,
};
const request: ExperimentRequest = {
  universe: "personal",
  codes: [],
  industries: [],
  exclude_st: true,
  as_of: null,
  compare_to: "previous_session",
  swing_reversal_pct: 5,
  variants: [{ name: "原条件", conditions: [rule] }],
};

function mount() {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(api, "experimentPrefill").mockResolvedValue(request);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/experiments"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("edits a duplicate without modifying the AI request, explains disagreement, and preserves the whole replay scope", async () => {
  const run = vi
    .spyOn(api, "runExperiment")
    .mockImplementation(async (query) => {
      const data: ExperimentResult = {
        query,
        as_of: "2026-12-08",
        compared_at: "2026-12-07",
        common_data_date: null,
        common_data_count: 0,
        excluded_st: 1,
        scope_codes: ["000001", "000002"],
        union_codes: ["000001"],
        intersection_codes: [],
        warnings: [],
        variants: query.variants.map(({ name }, i) => ({
          name,
          coverage: {
            total: 2,
            evaluated: 2,
            matched: i ? 0 : 1,
            missing: 0,
            excluded_st: 1,
            self_matches_excluded: 0,
          },
          near_miss: 0,
          comparison: {
            comparable: 2,
            entered: i ? 0 : 1,
            continued: 0,
            unchanged: i ? 2 : 1,
            exited: 0,
            uncertain: 0,
            excluded: 0,
          },
        })),
        rows: [
          {
            symbol: "000001",
            name: "测试甲",
            industry: null,
            outcomes: query.variants.map(({ name, conditions }, i) => ({
              name,
              near_miss: false,
              previous: { matched: false },
              status: i ? "unchanged" : "entered",
              current: {
                matched: !i,
                conditions: [
                  {
                    condition: conditions[0]!,
                    actual: 2,
                    matched: !i,
                    bound: "exact",
                  },
                ],
              },
            })),
          },
        ],
      };
      return data;
    });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "复制为新组" }));
  fireEvent.change(screen.getByLabelText("条件 1 数值"), {
    target: { value: "2" },
  });
  expect(run).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "运行对照" }));
  fireEvent.click(await screen.findByRole("button", { name: /各组有分歧/ }));
  expect(run.mock.calls[0]![0].variants[0]).toEqual(request.variants[0]);
  expect(run.mock.calls[0]![0].variants[1]!.conditions[0]!.value).toBe(2);
  fireEvent.click(
    screen.getByRole("button", { name: "测试甲 · 原条件 · 命中" }),
  );
  const evidence = document.querySelector<HTMLElement>(
    ".experiment-breakdown",
  )!;
  expect(within(evidence).getByText(/> 1.5天/)).toBeVisible();
  expect(within(evidence).getByText("2天")).toBeVisible();
  const href = document.querySelector<HTMLAnchorElement>(
    "a[download='replay.json']",
  )!.href;
  expect(JSON.parse(decodeURIComponent(href.split(",")[1]!))).toMatchObject({
    codes: ["000001", "000002"],
    universe: "codes",
    exclude_st: true,
    industries: [],
    as_of: "2026-12-08",
    compare_to: "2026-12-07",
  });
  fireEvent.change(screen.getByLabelText("条件 1 数值"), {
    target: { value: "3" },
  });
  expect(screen.queryByText(/任一组命中/)).not.toBeInTheDocument();
});
it("validates imported conditions before showing them and never executes on import", async () => {
  const run = vi.spyOn(api, "runExperiment");
  const validate = vi.spyOn(api, "validateExperiment").mockResolvedValue({
    ...request,
    boards: ["star", "bse"],
    variants: [{ name: "新问题", conditions: [rule] }],
  });
  mount();
  const input = await screen.findByLabelText("选择条件文件");
  fireEvent.change(input, {
    target: { files: [{ text: async () => JSON.stringify(request) }] },
  });
  expect(await screen.findByDisplayValue("新问题")).toBeVisible();
  fireEvent.click(screen.getByText("范围与日期"));
  expect(screen.getByRole("button", { name: "科创板" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(screen.getByRole("button", { name: "北交所" }));
  const href = document.querySelector<HTMLAnchorElement>(
    "a[download='experiment.json']",
  )!.href;
  expect(JSON.parse(decodeURIComponent(href.split(",")[1]!)).boards).toEqual([
    "star",
  ]);
  expect(validate).toHaveBeenCalledWith(request);
  expect(run).not.toHaveBeenCalled();
});
