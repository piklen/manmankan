import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { dimensionsError, ProgramDimensions, type Dimensions } from "./ProgramDimensions";

afterEach(cleanup);

function Harness({ initial = {}, locked = false }: { initial?: Dimensions; locked?: boolean }) {
  const [value, change] = useState(initial);
  return <>
    <ProgramDimensions value={value} onChange={change} locked={locked} />
    <div data-testid="error">{dimensionsError(value)}</div>
    <output data-testid="json">{JSON.stringify(value)}</output>
  </>;
}

const result = (): Dimensions => JSON.parse(screen.getByTestId("json").textContent ?? "{}");
const edit = (name: string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByText(name));
const open = () => fireEvent.click(document.querySelector("summary")!);

it("通过表单设置市场、跨周期、财务与资金变量，保留明确来源", () => {
  render(<Harness />);
  open();
  click("按历史时点还原成员与行业");
  click("市场环境");
  edit("市场变量 1 名称", "参照");
  edit("市场变量 1 字段", "return_pct");
  expect(screen.getByTestId("error")).toHaveTextContent("代码");
  edit("市场变量 1 基准", "000300.SH");
  edit("市场变量 1 日数", "12");
  click("财务");
  click("估值");
  click("资金");
  click("周月线");
  click("分钟");
  edit("研究变量 1 字段", "or_yoy");
  edit("研究变量 2 字段", "pb");
  edit("研究变量 3 字段", "buy_lg_amount");
  expect(screen.getByLabelText("研究变量 3 字段")).toHaveDisplayValue("大单净流入额（万元）");
  edit("研究变量 4 周期", "month");
  edit("研究变量 4 周期数", "3");
  edit("研究变量 5 开始", "09:30");
  edit("研究变量 5 结束", "10:00");
  edit("研究变量 5 数据源", "tushare");
  expect(screen.getByTestId("error")).toBeEmptyDOMElement();
  expect(result()).toMatchObject({
    historical_scope: {},
    market: { 参照: { field: "return_pct", window: 12, benchmark: "000300.SH" } },
    inputs: {
      财务1: { kind: "finance", field: "or_yoy" },
      估值1: { kind: "valuation", field: "pb" },
      资金1: { kind: "moneyflow", field: "buy_lg_amount" },
      周月线1: { kind: "period", period: "month", window: 3 },
      分钟1: { kind: "minute", start: "09:30", end: "10:00", provider: "tushare" },
    },
  });
});

it("实验参数保留尚在编辑的文本，组合、验证起点和移除操作相互独立", () => {
  render(<Harness />);
  open();
  click("添加参数");
  edit("参数 1 名称", "门槛");
  edit("参数 1 取值", "0，2.5, -");
  expect(screen.getByTestId("error")).toHaveTextContent("数值");
  edit("参数 1 取值", "0，2.5, -1");
  click("添加参数");
  edit("参数 2 取值", "1, 2");
  edit("验证起点（选填）", "2025-12-01");
  expect(result().sweep).toEqual({ axes: { 门槛: [0, 2.5, -1], 参数1: [1, 2] }, validation_start: "2025-12-01" });
  fireEvent.click(screen.getByLabelText("移除参数 1"));
  expect(result().sweep?.axes).toEqual({ 参数1: [1, 2] });
  fireEvent.click(screen.getByLabelText("移除参数 1"));
  expect(result().sweep).toBeNull();
});

it("成本必须明确填写，允许零费率，固定范围不可切换历史目录", () => {
  render(<Harness locked />);
  open();
  expect(screen.getByLabelText("按历史时点还原成员与行业")).toBeDisabled();
  click("模拟成交约束与成本");
  expect(screen.getByLabelText("单边佣金（基点）")).toHaveValue(null);
  expect(screen.getByTestId("error")).toHaveTextContent("填完整");
  edit("初始股数", "500");
  edit("成交占比上限（%）", "0.5");
  for (const text of ["每笔最低佣金（元）", "单边佣金（基点）", "单边过户费（基点）", "期末印花税（基点）", "单边滑点（基点）"]) {
    edit(text, "0");
  }
  expect(screen.getByTestId("error")).toBeEmptyDOMElement();
  expect(result().execution).toMatchObject({ max_participation_pct: 0.5, shares: 500, slippage_bps: 0 });
  edit("单边滑点（基点）", "");
  expect(screen.getByTestId("error")).toHaveTextContent("填完整");
});

it("修改名称时不丢失导入程序内的历史区间、公告和分钟柱", () => {
  const initial: Dimensions = {
    historical_scope: { periods: [{ start: "2025-12-01", name: "样本", code: "000001" }] },
    inputs: {
      财务: { kind: "finance", field: "roe", rows: [{ symbol: "000001", ann_date: "2025-10-15", end_date: "2025-09-30", value: 1 }] },
      分钟: {
        kind: "minute", field: "close", start: "09:30", end: "09:35", freq: 5,
        rows: [{ symbol: "000001", date: "2025-12-01", time: "09:35", open: 1, high: 1, low: 1, close: 1 }],
      },
    },
  };
  render(<Harness initial={initial} />);
  open();
  edit("研究变量 2 名称", "开盘区间");
  expect(result().historical_scope).toEqual(initial.historical_scope);
  expect(result().inputs).toEqual({ 财务: initial.inputs?.财务, 开盘区间: initial.inputs?.分钟 });
});
