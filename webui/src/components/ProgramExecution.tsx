import type { ProgramResult, ProgramRow, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";
import { points } from "./ProgramPaths";

type Paths = NonNullable<ProgramRow["execution"]>;
type Totals = NonNullable<ProgramResult["execution"]>;
const statuses = { complete: "完整", blocked: "受阻", missing: "缺资料", pending: "未到期" };

function reason(code: string, missing: boolean) {
  if (code === "t_plus_one") return "同日往返受 T+1 限制";
  if (code === "entry_upper_limit") return "次日开盘涨停";
  if (code === "exit_lower_limit") return "退出端点跌停";
  const labels: Record<string, string> = {
    suspension: missing ? "缺停复牌记录" : "停牌",
    quote: "缺行情、成交量或复权因子",
    limits: "涨跌停价格缺失或有矛盾",
    no_volume: "无成交量",
    participation: "超过成交量占比上限",
  };
  const key = code.replace(/^(entry|exit)_/, "");
  return Object.hasOwn(labels, key) ? (code.startsWith("entry_") ? "起点" : "期末") + labels[key] : code;
}

function reasonList(reasons: Record<string, number>, missing: boolean) {
  return Object.entries(reasons).map(([code, count]) => (
    <small key={code}>{reason(code, missing)} · {count} 次</small>
  ));
}

export function ExecutionReport({
  rows, options,
}: {
  rows?: Totals;
  options?: ResearchProgram["execution"];
}) {
  if (!rows?.length || !options) return null;
  return (
    <section className="program-report program-execution" aria-label="模拟成交统计">
      <section>
        <h3>成交模拟 · 每次 {number(options.shares, 0)} 股</h3>
        <p>次日开盘至{options.exit_at === "next_open" ? "持满 N 场后的次日开盘" : "窗口末收盘"}，固定两端，各事件独立模拟。平均数和净变化为正的占比只使用完整模拟样本。</p>
        <p>
          单边最多占当日成交量 {options.max_participation_pct}% · 单边佣金 {options.commission_bps} 基点，最低 {options.min_commission} 元
          · 单边滑点 {options.slippage_bps} 基点 · 单边过户费 {options.transfer_bps} 基点 · 期末印花税 {options.stamp_tax_bps} 基点
        </p>
        <div className="table-scroll">
          <table aria-label="各窗口模拟成交">
            <thead>
              <tr>
                <th>交易日</th><th>完整 / 事件</th><th>平均毛变化</th><th>平均成本影响</th>
                <th>平均净变化</th><th>净变化为正</th><th>受阻</th><th>未到期</th><th>缺资料</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.window}>
                  <td>后 {r.window} 日</td>
                  <td>{r.complete} / {r.total}</td>
                  <td>{percent(r.mean_gross_pct, 2)}</td>
                  <td>{points(r.mean_cost_pct)}</td>
                  <td><strong>{percent(r.mean_net_pct, 2)}</strong></td>
                  <td>{percent(r.positive_ratio_pct)}</td>
                  <td>{r.blocked}{reasonList(r.blocked_reasons, false)}</td>
                  <td>{r.pending}</td>
                  <td>{r.missing}{reasonList(r.missing_reasons, true)}
                    {!!r.missing_dates?.length && <details><summary>缺口日期</summary>{r.missing_dates.join("、")}</details>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </section>
  );
}

export function ExecutionEvidence({ rows }: { rows?: Paths }) {
  if (!rows?.length) return null;
  return (
    <section className="program-report program-execution" aria-label="模拟成交明细">
      <h3>每次模拟的价格与费用</h3>
      <p>两端显示当日原价，按因子折算期末等价股数。费用单位为元。</p>
      <div className="table-scroll">
        <table aria-label="模拟路径证据">
          <thead>
            <tr>
              <th>交易日</th><th>状态</th><th>次日开盘</th><th>退出端点</th><th>持有最低变化</th><th>毛变化</th>
              <th>成本影响</th><th>净变化</th><th>期末等价股数</th><th>两端佣金</th>
              <th>过户费</th><th>印花税</th><th>滑点</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.window}>
                <td>后 {r.window} 日</td>
                <td>{statuses[r.status]}{r.reason && <small>{reason(r.reason, r.status === "missing")}</small>}</td>
                <td>{number(r.entry_open)}<small>{r.entry_date}</small></td>
                <td>{number(r.exit_open ?? r.exit_close)}<small>{r.exit_date} {r.exit_at === "next_open" ? "开盘" : "收盘"}</small></td>
                <td>{percent(r.holding_low_pct, 2)}</td>
                <td>{percent(r.gross_pct, 2)}</td>
                <td>{points(r.cost_pct)}</td>
                <td>{percent(r.net_pct, 2)}</td>
                <td>{number(r.equivalent_exit_shares, 4)}</td>
                <td>{number(r.entry_commission)} / {number(r.exit_commission)}</td>
                <td>{number(r.transfer_fee)}</td>
                <td>{number(r.stamp_tax)}</td>
                <td>{number(r.slippage)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
