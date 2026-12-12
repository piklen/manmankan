import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type ProgramResult } from "../api/client";
import { ProgramPage } from "./ProgramPage";

const day = "2026-12-08";
const row = {
  symbol: "000001", name: "记录样本", industry: "示例行业", date: day, close: 12,
  paths: [], values: {}, peer_counts: {},
};
const saved: ProgramResult = {
  program: {
    title: "文件中的研究", event: "close > 0", as_of: day,
    universe: "codes", codes: [row.symbol], exclude_st: false, swing_reversal_pct: 5,
    sample_policy: "every", lookback_days: 1, detail_limit: 200, detail_offset: 0,
  },
  as_of: day, first_date: day, scope_codes: [row.symbol], truncated: false,
  warnings: [], current: [row], events: [row], summaries: [],
  coverage: {
    total: 1, evaluated: 1, matched: 1, missing: 0, excluded_st: 0,
    historical_total: 1, historical_matched: 1, historical_evaluated: 1, events: 1,
  },
};
const file = { ...saved, program: { ...saved.program, as_of: null }, matched_codes: [row.symbol] };

function mount(client = new QueryClient()) {
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={["/studies/program"]}><ProgramPage /></MemoryRouter>
  </QueryClientProvider>);
  return client;
}
function upload(data: unknown = file, size = 2048) {
  const text = typeof data === "string" ? data : JSON.stringify(data);
  fireEvent.change(screen.getByLabelText("选择程序或完整结果"), {
    target: { files: [{ size, text: async () => text }] },
  });
}
const edit = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const warning = "外部文件 · 未在本机复算";

beforeEach(() => {
  vi.spyOn(api, "programExamples").mockResolvedValue([]);
  vi.spyOn(api, "replayProgram").mockResolvedValue(saved);
  vi.spyOn(api, "validateProgram");
  vi.spyOn(api, "runProgram").mockResolvedValue(saved);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("按校验返回的实际截止日显示文件，编辑、恢复和离开后均保留来源提示，重跑后移除", async () => {
  const client = mount();
  upload();
  expect(await screen.findByText(warning)).toBeInTheDocument();
  expect(screen.getByText(/无法证明数据/)).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "程序结果" })).toHaveTextContent(row.name);
  expect(screen.queryByLabelText("事件条件")).toBeNull();
  click("编辑程序");
  expect(screen.getByLabelText("截止日期")).toHaveValue(day);
  expect(api.replayProgram).toHaveBeenCalledWith(file);
  expect(api.runProgram).not.toHaveBeenCalled();
  expect(api.validateProgram).not.toHaveBeenCalled();
  edit("事件条件", "close > 8");
  expect(screen.queryByRole("region", { name: "程序结果" })).toBeNull();
  click("恢复导入结果");
  expect(screen.getByText(warning)).toBeInTheDocument();
  cleanup();
  mount(client);
  expect(screen.getByText(warning)).toBeInTheDocument();
  click("编辑程序");
  click("查看结果");
  expect(screen.getByText(warning)).toBeInTheDocument();
  click("编辑程序");
  click("运行程序");
  await waitFor(() => expect(api.runProgram).toHaveBeenCalledOnce());
  expect(vi.mocked(api.runProgram).mock.calls[0]?.[0]).toMatchObject({ sync: false, program: { as_of: day } });
  await screen.findByRole("region", { name: "程序结果" });
  expect(screen.queryByText(warning)).toBeNull();
});

it("导入前保护待校验的 JSON 草稿，明确载入后重置联网选项", async () => {
  mount();
  fireEvent.click(screen.getByLabelText("本次联网补齐缺失行情"));
  fireEvent.click(screen.getByText("编辑程序 JSON"));
  edit("程序 JSON", "{");
  upload();
  await screen.findByRole("button", { name: "载入文件结果" });
  expect(screen.getByLabelText("程序 JSON")).toHaveValue("{");
  click("保留当前草稿");
  expect(screen.queryByText(warning)).toBeNull();
  expect(screen.getByLabelText("程序 JSON")).toHaveValue("{");
  upload();
  await screen.findByRole("button", { name: "载入文件结果" });
  click("载入文件结果");
  expect(screen.getByText(warning)).toBeInTheDocument();
  click("编辑程序");
  expect(screen.getByLabelText("程序名称")).toHaveValue(saved.program.title);
  expect(screen.getByLabelText("本次联网补齐缺失行情")).not.toBeChecked();
});

it("错误文件不会覆盖当前内容，拒绝将精简文件当作可还原的完整结果", async () => {
  mount();
  edit("程序名称", "本地草稿");
  upload("{");
  await screen.findByText(/JSON 格式有误/);
  upload({ coverage: saved.coverage, matched_codes: [] });
  await screen.findByText(/精简输出/);
  upload(file, 64 * 1024 * 1024 + 1);
  await screen.findByText(/64 MiB/);
  expect(api.replayProgram).not.toHaveBeenCalled();
  vi.mocked(api.replayProgram).mockRejectedValue(new Error("截止日名单、覆盖或范围不一致"));
  upload();
  await screen.findByText(/截止日名单/);
  expect(screen.getByLabelText("程序名称")).toHaveValue("本地草稿");
  expect(api.runProgram).not.toHaveBeenCalled();
});

it("手动载入本机研究时保护旧稿，不自动复算", async () => {
  const list = vi.spyOn(api, "localPrograms").mockResolvedValue([
    { id: "second", title: "较新记录", as_of: day, saved_at: "2026-12-09T06:00:00Z",
      engine_version: null, matched: 1, events: 2 },
  ]);
  const open = vi.spyOn(api, "localProgram").mockResolvedValue(saved);
  mount();
  expect(list).not.toHaveBeenCalled();
  edit("程序名称", "旧稿");
  click("本机研究");
  fireEvent.click(await screen.findByRole("button", { name: /较新记录/ }));
  await screen.findByRole("button", { name: "载入本机结果" });
  expect(screen.getByLabelText("程序名称")).toHaveValue("旧稿");
  expect(open).toHaveBeenCalledWith("second");
  click("载入本机结果");
  expect(screen.getByText("本机研究 · 尚未复算")).toBeVisible();
  expect(screen.queryByText(warning)).toBeNull();
  expect(screen.getByRole("region", { name: "程序结果" })).toHaveTextContent(row.name);
  expect(api.runProgram).not.toHaveBeenCalled();
  expect(api.replayProgram).not.toHaveBeenCalled();
  click("编辑程序");
  expect(screen.getByLabelText("截止日期")).toHaveValue(day);
  click("查看结果");
  expect(screen.getByText("本机研究 · 尚未复算")).toBeVisible();
});
