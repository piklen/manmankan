import type { ProgramResult, ProgramRow, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";

type Summary = ProgramResult["summaries"][number];
type Path = ProgramRow["paths"][number];
type Options = ResearchProgram["paths"];

export const pathLabels = {
  complete: "已完成",
  pending: "未到期",
  missing: "有缺口",
};

function milestones(options: Options) {
  const items: [
    keyof Pick<Summary, "rise" | "fall" | "drawdown" | "first_below" | "recovery" | "repeat">,
    string,
  ][] = [];
  if (options?.rise_pct) items.push(["rise", `上涨达 ${options.rise_pct}%`]);
  if (options?.fall_pct) items.push(["fall", `下跌达 ${options.fall_pct}%`]);
  if (options?.drawdown_pct) items.push(["drawdown", `回撤达 ${options.drawdown_pct}%`]);
  items.push(["first_below", "跌破事件收盘"], ["recovery", "跌破后收复"], ["repeat", "再次满足条件"]);
  return items;
}

export function ProgramPaths({ result }: { result: ProgramResult }) {
  const { summaries } = result;
  if (!summaries.length) return null;
  return (
    <section className="program-paths" aria-label="后续路径汇总">
      <h3>事件后的变化</h3>
      <p>从事件收盘起算，只用完整窗口统计涨跌。未到期和缺行情分别列出。</p>
      <div className="table-scroll">
        <table aria-label="各窗口表现">
          <thead>
            <tr>
              <th>交易日</th>
              <th>完整样本</th>
              <th>收盘上涨占比</th>
              <th>涨跌中位数</th>
              <th>平均涨跌</th>
              <th>平均最高涨跌</th>
              <th>平均最低涨跌</th>
              <th>未到期</th>
              <th>有缺口</th>
            </tr>
          </thead>
          <tbody>
            {summaries.map((row) => (
              <tr key={row.window}>
                <td>后 {row.window} 日</td>
                <td>
                  {row.complete} / {row.total}
                </td>
                <td>
                  <div className="program-ratio">
                    <span aria-hidden>
                      <i style={{ width: `${row.positive_ratio_pct ?? 0}%` }} />
                    </span>
                    {percent(row.positive_ratio_pct)}
                  </div>
                </td>
                <td>{percent(row.median_return_pct, 2)}</td>
                <td>{percent(row.mean_return_pct, 2)}</td>
                <td>{percent(row.mean_high_pct, 2)}</td>
                <td>{percent(row.mean_low_pct, 2)}</td>
                <td>{row.pending}</td>
                <td>{row.missing}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>查看触发次数、占比和耗时</summary>
        <p>
          按收盘价判断。收复以曾跌破的完整样本为分母，从首次跌破开始计时。再次满足仅使用能判断是否重现的完整样本。
        </p>
        <div className="table-scroll">
          <table aria-label="窗口内首次触发统计">
            <thead>
              <tr>
                <th>窗口</th>
                <th>首次触发</th>
                <th>发生 / 可核对</th>
                <th>占比</th>
                <th>天数中位数</th>
                <th>平均天数</th>
              </tr>
            </thead>
            <tbody>
              {summaries.map((row) =>
                milestones(result.program.paths).map(([key, label]) => {
                  const rate = row[key];
                  return (
                    rate && (
                      <tr key={`${row.window}-${key}`}>
                        <td>{row.window} 日</td>
                        <td>{label}</td>
                        <td>
                          {rate.count} / {rate.denominator}
                        </td>
                        <td>{percent(rate.ratio_pct)}</td>
                        <td>{number(rate.median_days, 1)}</td>
                        <td>{number(rate.mean_days, 1)}</td>
                      </tr>
                    )
                  );
                }),
              )}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

function pointText(path: Path, key: ReturnType<typeof milestones>[number][0]) {
  const event = path[key];
  if (!event) {
    if (key === "repeat" && !path.repeat_known) return "未知";
    if (path.status !== "complete") return "尚未确认";
    if (key === "recovery" && !path.first_below) return "未跌破";
    return "未出现";
  }
  let detail = `${event.date} · 第 ${event.day} 日 · 收盘 ${number(event.close)}`;
  if (key === "drawdown" && path.drawdown)
    detail += ` · 较 ${path.drawdown.peak_date} 收盘峰值回撤 ${percent(path.drawdown.drawdown_pct, 2)}`;
  if (key === "recovery") detail += ` · 跌破后 ${path.recovery_days} 日收复`;
  return detail;
}

export function RowPaths({ row, options }: { row: ProgramRow; options: Options }) {
  if (!row.paths.length) return null;
  return (
    <section className="row-paths">
      <h3>后续路径</h3>
      {row.paths.map((path, index) => (
        <details key={path.window} open={index === 0}>
          <summary>
            后 {path.window} 日 · {pathLabels[path.status]} · 已观察 {path.observed_days} 日
            {path.return_pct != null && ` · ${percent(path.return_pct, 2)}`}
          </summary>
          {path.missing_date && <p>{path.missing_date} 出现缺口，自该日起无法连续核对。</p>}
          <dl>
            {path.end_date && (
              <div>
                <dt>窗口结束</dt>
                <dd>{path.end_date}</dd>
              </div>
            )}
            {path.high && (
              <div>
                <dt>最高价</dt>
                <dd>
                  {path.high.date} · {number(path.high.price)}（{percent(path.high.return_pct, 2)}）
                </dd>
              </div>
            )}
            {path.low && (
              <div>
                <dt>最低价</dt>
                <dd>
                  {path.low.date} · {number(path.low.price)}（{percent(path.low.return_pct, 2)}）
                </dd>
              </div>
            )}
            {milestones(options).map(([key, label]) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>{pointText(path, key)}</dd>
              </div>
            ))}
          </dl>
        </details>
      ))}
    </section>
  );
}
