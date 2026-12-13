import type { ProgramResult, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";
import { marketNames } from "./ProgramDimensions";

type MarketField = NonNullable<ResearchProgram["market"]>[string];

export function marketValue(input: MarketField, value?: number | null) {
  if (value == null) return "未知";
  if (input.field === "valid_count") return `${number(value, 0)} 只`;
  if (input.field === "amount_yi") return `${number(value, 2)} 亿元`;
  return percent(value, 2);
}

export function marketLabel(input: MarketField) {
  const name = marketNames[input.field];
  return input.benchmark ? `${input.benchmark} · ${input.window} 日${name}` : name;
}

function dailyChange(count?: number, previous?: number) {
  if (count == null || previous == null) return "—";
  const n = count - previous;
  return n === 0 ? "持平" : `${n > 0 ? "+" : ""}${number(n, 0)}`;
}

export function ProgramMarket({ result }: { result: ProgramResult }) {
  const scope = result.scope_daily ?? {};
  const days = Object.keys(scope);
  const history = days.length > 0;
  const fields = Object.entries(result.program.market ?? {});
  const market = new Map((result.market ?? []).map((row) => [row.date, row]));
  const allDates = Array.from(new Set([...days, ...market.keys()])).sort().reverse();
  const showTotal = fields.some(([, field]) => !field.benchmark && field.field !== "valid_count")
    && !fields.some(([, field]) => field.field === "valid_count");
  return (
    <section className="program-report program-market" aria-label="逐日市场与范围">
      <section>
        <h3>{history && "历史股票池"}{history && fields.length > 0 && "与"}{fields.length > 0 && "市场环境"} · {allDates.length} 个交易日</h3>
        {history && (
          <p>
            按{result.program.historical_scope?.periods ? "导入的名册区间" : "历史上市、简称和行业记录"}逐日核对成员。
            数量变化与前一交易日比较，数量相同也可能发生成员变化。
          </p>
        )}
        {fields.length > 0 && <p>市场环境独立于所选股票池。全市场分布按当日有效 daily.pct_chg 统计，含 ST。缺失按日线与因子并集统计。</p>}
        <div className="table-scroll">
          <table aria-label="逐日范围与市场数值">
            <thead>
              <tr>
                <th>交易日</th>
                {history && <><th>范围内股票</th><th>数量变化</th></>}
                {showTotal && <th>全市场有涨跌幅</th>}
                {fields.map(([name, field]) => (
                  <th key={name}>
                    {name}
                    <small>{marketLabel(field)}</small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {allDates.map((date, i) => {
                const row = market.get(date);
                return (
                  <tr key={date}>
                    <td>{date}</td>
                    {history && <>
                      <td>{number(scope[date], 0)}</td>
                      <td>{dailyChange(scope[date], scope[allDates[i + 1] ?? ""])}</td>
                    </>}
                    {showTotal && <td>{number(row?.valid_stocks, 0)}<small>下跌 {number(row?.declining_stocks, 0)} · 缺失 {number(row?.missing_stocks, 0)}</small></td>}
                    {fields.map(([name, field]) => (
                      <td key={name}>{marketValue(field, row?.values[name])}</td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </section>
  );
}
