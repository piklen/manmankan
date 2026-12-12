import type { ResearchProgram } from "../api/client";
import { number } from "../lib/format";
import { barNames } from "../lib/program";
import { conditionLabel, fieldValue } from "../lib/study";
import { marketLabel, marketValue } from "./ProgramMarket";
import { inputName } from "./ProgramDimensions";

type Row = { values: Record<string, number | boolean | null> };

function metricFor(program: ResearchProgram, key: string) {
  return program.metrics && Object.hasOwn(program.metrics, key) ? program.metrics[key] : null;
}

export function inputLabel(program: ResearchProgram, key: string) {
  const market = program.market && Object.hasOwn(program.market, key) && program.market[key];
  if (market) return marketLabel(market);
  const input = program.inputs && Object.hasOwn(program.inputs, key) && program.inputs[key];
  if (!input) return undefined;
  const name = inputName(input);
  if (input.kind === "period") return `前 ${input.window} ${input.period === "week" ? "周" : "月"} · ${name}`;
  if (input.kind === "minute") return `${input.start}–${input.end} · ${input.freq} 分钟柱 · ${name}`;
  return name;
}

export function reading(row: Row, key: string, program: ResearchProgram) {
  const value = row.values[key];
  if (value == null) return "未知";
  if (typeof value === "boolean") return value ? "成立" : "不成立";
  const market = program.market && Object.hasOwn(program.market, key) && program.market[key];
  if (market) return marketValue(market, value);
  const metric = metricFor(program, key);
  return metric ? fieldValue(metric.field, value) : number(value, 4);
}

export function ProgramReadings({ row, program }: { row: Row; program: ResearchProgram }) {
  return (
    <dl>
      {Object.entries(row.values).map(([key, value]) => {
        const metric = metricFor(program, key);
        const bar = Object.hasOwn(barNames, key) ? barNames[key as keyof typeof barNames] : undefined;
        return (
          <div key={key}>
            <dt>
              {metric ? conditionLabel(metric) : bar ?? key}
              <small>{metric || bar ? key : inputLabel(program, key) ?? program.rules?.[key]}</small>
            </dt>
            <dd title={value == null ? "未知" : String(value)}>{reading(row, key, program)}</dd>
          </div>
        );
      })}
    </dl>
  );
}
