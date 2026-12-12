import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { ProgramResult } from "../api/client";
import { ProgramTimeline, type TimelineView } from "./ProgramTimeline";

type Timeline = NonNullable<NonNullable<ProgramResult["analysis"]>["timeline"]>;
const codes = {
  baseline: [], entered: [], continued: [], exited: [],
  previous_unknown: [], current_unknown: [], joined: [], left: [],
};
const changes = {
  comparable: 0, entered: 0, continued: 0, exited: 0,
  previous_unknown: 0, current_unknown: 0, joined: 0, left: 0,
};
const baseline = {
  date: "2026-04-30", total: 19, evaluated: 18, missing: 1, matched: 13,
  matched_pct: 100 * 13 / 18, eligible: false, events: 0, previous_date: null, changes: null,
  codes: { ...codes, baseline: Array.from({ length: 13 }, (_, i) => String(i + 1).padStart(6, "0")) },
};
const next = {
  date: "2026-05-06", total: 19, evaluated: 18, missing: 1, matched: 14,
  matched_pct: 100 * 14 / 18, eligible: true, events: 1, previous_date: baseline.date,
  changes: { comparable: 16, entered: 1, continued: 11, exited: 0, previous_unknown: 1, current_unknown: 1, joined: 1, left: 1 },
  codes: {
    ...codes, entered: ["000014"], continued: baseline.codes.baseline.slice(0, 11),
    previous_unknown: ["000019"], current_unknown: ["000012"], joined: ["000020"], left: ["000013"],
  },
};
function show(timeline: Timeline) {
  const onFollow = vi.fn();
  function Report() {
    const [view, set] = useState<TimelineView>();
    return <ProgramTimeline days={timeline} names={{ "000003": "样本丙" }} view={view} onView={set} onFollow={onFollow} />;
  }
  render(<MemoryRouter><Report /></MemoryRouter>);
  return onFollow;
}
afterEach(cleanup);

const click = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const list = () => within(screen.getByRole("table", { name: "逐日名单" }));

it("分开比较新命中、前日未知及范围变动，日线链接固定在原交易日", () => {
  show([baseline, next]);
  expect(screen.getByText(/实际入样 1 次/)).toHaveTextContent("两日均可判断 16 只");
  expect(screen.getByRole("heading", { name: /命中 14 .*77.78%/ })).toBeVisible();
  expect(list().queryByText("000012")).toBeNull();
  click(/新增 1/);
  expect(list().getAllByRole("row")).toHaveLength(2);
  expect(list().getByText("未命中")).toHaveAttribute("href", "/stock/000014?date=2026-04-30");
  expect(list().getByText("命中")).toHaveAttribute("href", "/stock/000014?date=2026-05-06");
  click(/未知 → 命中/);
  expect(list().getByText("未知")).toHaveAttribute("href", "/stock/000019?date=2026-04-30");
  click(/命中 → 未知/);
  expect(list().getByText("未知")).toHaveAttribute("href", "/stock/000012?date=2026-05-06");
  click(/范围外 → 命中/);
  expect(list().getByText("000020")).toBeVisible();
  click(/命中 → 范围外/);
  expect(list().getByText("000013")).toBeVisible();
  click(/退出 0/);
  expect(screen.getByText(/该组没有成员/)).toBeVisible();
});

it("首日无前序时只列命中，非采样日可查，切换日期和查找代码重置页码", () => {
  show([baseline, next]);
  click(/下一页/);
  expect(list().getByText("000020")).toBeVisible();
  click(/2026-04-30 · 命中/);
  expect(screen.getByText(/缺少前一交易日/)).toHaveTextContent("非入样日");
  expect(screen.queryByRole("button", { name: /新增/ })).toBeNull();
  expect(list().getByText("000001")).toBeVisible();
  click(/下一页/);
  expect(list().getByText("000013")).toBeVisible();
  fireEvent.change(screen.getByLabelText("查找逐日名单代码或简称"), { target: { value: "样本丙" } });
  expect(list().getAllByRole("row")).toHaveLength(2);
  expect(list().getByText("000003")).toBeVisible();
  fireEvent.change(screen.getByLabelText("核对日期"), { target: { value: next.date } });
  expect(screen.getByRole("button", { name: /2026-05-06 · 命中/ })).toHaveAttribute("aria-pressed", "true");
  expect(list().getByText("000001")).toBeVisible();
});

it("分母为零时占比未知，仍可核对前日命中后缺失的成员", () => {
  show([baseline, {
    ...next, matched_pct: null, matched: 0, evaluated: 0, missing: 19, events: 0,
    changes: { ...changes, current_unknown: 13 }, codes: { ...codes, current_unknown: baseline.codes.baseline },
  }]);
  expect(screen.getByRole("heading", { name: /占比未知/ })).toBeVisible();
  click(/命中 → 未知 13/);
  expect(list().getByText("000001")).toBeVisible();
});

it("追踪沿用原日期和整组代码，搜索、分页不截断名单，未知与范围变化组不能追踪", () => {
  const onFollow = show([baseline, next]);
  click(/下一页/);
  fireEvent.change(screen.getByLabelText("查找逐日名单代码或简称"), { target: { value: "000020" } });
  click(/追踪全部 14 只/);
  expect(onFollow).toHaveBeenCalledWith(next.date, "matched", [
    ...next.codes.continued, "000014", "000019", "000020",
  ]);
  fireEvent.change(screen.getByLabelText("查找逐日名单代码或简称"), { target: { value: "" } });
  click(/新增 1/);
  click(/追踪这组/);
  expect(onFollow).toHaveBeenCalledWith(next.date, "entered", ["000014"]);
  for (const label of [/退出 0/, /命中 → 未知/, /范围外 → 命中/]) {
    click(label);
    expect(screen.queryByRole("button", { name: /追踪/ })).toBeNull();
  }
  click(/2026-04-30 · 命中/);
  click(/追踪这组/);
  expect(onFollow).toHaveBeenCalledWith(baseline.date, "matched", baseline.codes.baseline);
});
