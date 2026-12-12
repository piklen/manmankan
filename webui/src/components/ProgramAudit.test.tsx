import { useState, type ComponentProps } from "react";
import { MemoryRouter } from "react-router-dom";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { ResearchProgram } from "../api/client";
import { AuditEditor, AuditResults, auditError } from "./ProgramAudit";

afterEach(cleanup);

type Audit = NonNullable<ComponentProps<typeof AuditEditor>["value"]>;
type Report = ComponentProps<typeof AuditResults>["report"];
const rules = { 收阳: "close > open", 缩量: "volume < lag(volume, 1)" };
const windows = [1, 3];
const options: Audit = { rules: Object.keys(rules), pairs: true, detail: "all" };
const program: ResearchProgram = {
  title: "示例", event: "close > 0", universe: "all", exclude_st: false, swing_reversal_pct: 5,
  sample_policy: "every", rules, paths: { windows }, lookback_days: 10, detail_limit: 10, detail_offset: 0,
  analysis: { audit: options, timeline: false, common_windows: false, only: true },
};

function Harness() {
  const [value, set] = useState<ComponentProps<typeof AuditEditor>["value"]>(null);
  return <>
    <AuditEditor value={value} onChange={set} rules={Object.keys(rules)} windows={windows} />
    <output>{JSON.stringify(value)}</output>
  </>;
}
const result = (): Audit => JSON.parse(screen.getByRole("status").textContent!);
const click = (name: string) => fireEvent.click(screen.getByLabelText(name));
const edit = (name: string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });

it("勾选、排序、移除按同一组命名条件更新，移除追溯目标时恢复整体", () => {
  render(<Harness />);
  click("核对条件贡献");
  expect(screen.getByRole("alert")).toHaveTextContent("请选择");
  click("缩量");
  click("收阳");
  expect(result().rules).toEqual(["缩量", "收阳"]);
  click("下移缩量");
  click("两两比较重复剔除");
  expect(result()).toEqual(options);
  click("查反例与未入样原因");
  edit("追溯条件", "收阳");
  edit("追溯视角", "marginal");
  edit("追溯分组", "removed");
  edit("追溯窗口", "3");
  edit("按后续结果查反例", "positive");
  edit("跳过条数", "30");
  expect(result().trace).toMatchObject({
    rule: "收阳", mode: "marginal", status: "removed", window: 3, outcome: "positive", offset: 30,
  });
  click("移除条件收阳");
  expect(result().trace).toMatchObject({ mode: "standalone", rule: null, offset: 0 });
  expect(screen.getByLabelText("追溯视角")).toBeDisabled();
  edit("追溯分组", "unselected");
  expect(result().trace).toMatchObject({ status: "unselected", outcome: null, window: null });
  expect(screen.getByRole("alert")).toHaveTextContent("股票代码");
  edit("股票代码（选填）", "000001，");
  expect(screen.getByLabelText("股票代码（选填）")).toHaveValue("000001，");
  edit("股票代码（选填）", "000001，600001");
  edit("交易日（选填）", "2026-12-07 2026-12-08");
  expect(result().trace).toMatchObject({ codes: ["000001", "600001"], dates: ["2026-12-07", "2026-12-08"] });
  expect(screen.queryByRole("alert")).toBeNull();
  click("核对条件贡献");
  expect(result()).toBeNull();
});

it("校验命名引用、过期窗口与输入范围", () => {
  expect(auditError(options, ["收阳"], windows)).toContain("缩量");
  const trace = { mode: "standalone", status: "all", offset: 0, limit: 5 } as const;
  expect(auditError({ ...options, trace: { ...trace, window: 7 } }, options.rules, windows)).toContain("窗口");
  expect(auditError({ ...options, trace: { ...trace, limit: 0 } }, options.rules, windows)).toContain("500");
  expect(auditError({ ...options, trace: { ...trace, codes: ["1"] } }, options.rules, windows)).toContain("六位");
});

const stats = {
  complete: 1, pending: 0, missing: 0, positive: 1,
  positive_ratio_pct: 100, mean_return_pct: 3.5, median_return_pct: 3.5,
};
const one = {
  window: 1, kept: stats, removed: { ...stats, positive: 0, positive_ratio_pct: 0 },
  known: { ...stats, complete: 2, positive_ratio_pct: 50 }, unknown: stats,
  positive_delta_pp: 50, mean_delta_pp: 2, median_delta_pp: 2,
};
const three = { ...one, window: 3, positive_delta_pp: null, mean_delta_pp: null, median_delta_pp: null };
const overall = { total: 3, kept: 1, removed: 1, unknown: 1, windows: [one, three] };
const report: Report = {
  overall,
  rules: Object.keys(rules).map(name => ({
    name, standalone: overall, marginal: { ...overall, total: 2, unknown: 0, windows: [] }, funnel: overall,
  })),
  pairs: [{
    left: "收阳", right: "缩量", known: 2, unknown: 1, both_kept: 1,
    both_removed: 1, only_left_removed: 0, only_right_removed: 0, overlap_pct: 100,
  }],
  trace: null,
};

it("区分整体分母、各视角的窗口、无完整样本与仅计数", () => {
  render(<AuditResults report={report} program={program} />);
  const table = () => screen.getByRole("table", { name: "分组完整样本" });
  expect(table()).toHaveTextContent("可判断原池1 / 250%");
  expect(screen.getByText(/保留组减去可判断原池/)).toHaveTextContent("50 个百分点");
  edit("统计窗口", "3");
  expect(screen.getByText(/保留组减去可判断原池/)).toHaveTextContent("上涨占比变化 —");
  edit("逐项视角", "marginal");
  fireEvent.click(screen.getByRole("button", { name: "缩量" }));
  expect(screen.getByText(/该视角只返回计数/)).toBeInTheDocument();
  expect(screen.getByText(rules.缩量)).toBeInTheDocument();
  edit("逐项视角", "funnel");
  expect(screen.getByText(/上一步明确通过/)).toBeInTheDocument();
  expect(table()).toBeInTheDocument();
  fireEvent.click(screen.getByText(/查看重复剔除/));
  expect(screen.getByRole("table", { name: "两两剔除重合" })).toHaveTextContent("100%");
});

it("追溯可按股票日查看当日公式证据，范围外保留原因并隐藏分项", () => {
  const common = {
    symbol: "000001", date: "2026-12-08", name: "示例", industry: "行业", in_scope: true, eligible: true,
    matched: true, sampled: true, status: "removed" as const, reason: null, failed: ["收阳"], unknown: ["缩量"],
    values: { 收阳: false, 缩量: null, close: 10 }, peer_counts: { 同行: 8 },
    windows: [{ window: 3, status: "pending" as const, return_pct: null }],
  };
  const withTrace: Report = {
    ...report, trace: { total: 32, offset: 2, truncated: true, rows: [
      common,
      { ...common, symbol: "000002", in_scope: false, sampled: false, matched: null, windows: [],
        status: "unselected", reason: "当日不在研究范围内", values: {}, peer_counts: {}, failed: [], unknown: [] },
    ] },
  };
  render(<MemoryRouter><AuditResults report={withTrace} program={program} /></MemoryRouter>);
  const proof = () => within(screen.getByRole("region", { name: "追溯证据" }));
  expect(screen.getByText(/跳过条数/)).toHaveTextContent("设为 4");
  expect(proof().getByText(rules.收阳)).toBeInTheDocument();
  expect(proof().getByText("未到期")).toBeInTheDocument();
  expect(proof().getByRole("link")).toHaveAttribute("href", "/stock/000001?date=2026-12-08");
  fireEvent.click(screen.getByRole("button", { name: "查看 000002 2026-12-08 的证据" }));
  expect(proof().getByText(/当日不在研究范围内/)).toBeInTheDocument();
  expect(proof().queryByText("当日分项")).toBeNull();
});
