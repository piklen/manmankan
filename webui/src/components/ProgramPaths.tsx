import type { FollowResult, ProgramResult, ProgramRow, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";

type Summary = FollowResult["summaries"][number] &
  Partial<Pick<ProgramResult["summaries"][number], "repeat">>;
type Path = FollowResult["rows"][number]["paths"][number] &
  Partial<Pick<ProgramRow["paths"][number], "repeat" | "repeat_known">>;
type Context = Pick<ResearchProgram, "benchmark"> & {
  paths?: Pick<FollowResult, "rise_pct" | "fall_pct" | "drawdown_pct"> | null;
};

export const pathLabels = {
  complete: "已完成",
  pending: "未到期",
  missing: "有缺口",
};

function milestones(options: Context["paths"], withRepeat: boolean) {
  const items: [
    keyof Pick<Summary, "rise" | "fall" | "drawdown" | "first_below" | "recovery" | "repeat">,
    string,
  ][] = [];
  if (options?.rise_pct) items.push(["rise", `上涨达 ${options.rise_pct}%`]);
  if (options?.fall_pct) items.push(["fall", `下跌达 ${options.fall_pct}%`]);
  if (options?.drawdown_pct) items.push(["drawdown", `回撤达 ${options.drawdown_pct}%`]);
  items.push(["first_below", "跌破事件收盘"], ["recovery", "跌破后收复"]);
  if (withRepeat) items.push(["repeat", "再次满足条件"]);
  return items;
}

export const points = (value?: number | null) => (value == null ? "—" : `${number(value, 2)} 个百分点`);

function distributions(row: Summary, benchmark: ResearchProgram["benchmark"]) {
  const close = {
    count: row.complete,
    mean_pct: row.mean_return_pct,
    median_pct: row.median_return_pct,
    p10_pct: row.return_p10_pct,
    p90_pct: row.return_p90_pct,
    positive_ratio_pct: row.positive_ratio_pct,
  };
  const stats: [string, Summary["next_open"], boolean?][] = [
    ["收盘涨跌", close],
    ["次日开盘至期末", row.next_open],
    ["次日开盘缺口", row.gap],
    ["最大收盘回撤", row.max_drawdown],
  ];
  if (benchmark) stats.push(["较基准超额", row.excess, true]);
  return stats;
}

export function ProgramPaths({
  program,
  summaries,
  title = "事件后的变化",
}: {
  program: Context;
  summaries: Summary[];
  title?: string;
}) {
  if (!summaries.length) return null;
  return (
    <section className="program-paths" aria-label={title}>
      <h3>{title}</h3>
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
              {program.benchmark && <th>较基准平均超额</th>}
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
                {program.benchmark && (
                  <td>
                    {points(row.excess.mean_pct)}
                    <small>可核对 {row.excess.count} 次</small>
                  </td>
                )}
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
        <summary>查看次日开盘、回撤{program.benchmark && "、基准超额"}和分位数</summary>
        <p>
          开盘缺口比较次日开盘和事件收盘，最大回撤从含事件日在内的收盘峰值计算。分母取各项有数据的完整样本。
          {program.benchmark && `超额为个股同期涨跌幅减去 ${program.benchmark} 涨跌幅。`}
        </p>
        <div className="table-scroll">
          <table aria-label="路径分布">
            <thead>
              <tr>
                <th>交易日</th>
                <th>统计项目</th>
                <th>可核对 / 完整</th>
                <th>中位数</th>
                <th>平均值</th>
                <th>第 10 百分位</th>
                <th>第 90 百分位</th>
                <th>大于零占比</th>
              </tr>
            </thead>
            <tbody>
              {summaries.map((row) =>
                distributions(row, program.benchmark).map(([label, values, isExcess]) => {
                  const display = (value: number | null) =>
                    isExcess ? points(value) : percent(value, 2);
                  return (
                    <tr key={row.window + label}>
                      <td>后 {row.window} 日</td>
                      <td>{label}</td>
                      <td>
                        {values.count} / {row.complete}
                      </td>
                      <td>{display(values.median_pct)}</td>
                      <td>{display(values.mean_pct)}</td>
                      <td>{display(values.p10_pct)}</td>
                      <td>{display(values.p90_pct)}</td>
                      <td>{percent(values.positive_ratio_pct)}</td>
                    </tr>
                  );
                }),
              )}
            </tbody>
          </table>
        </div>
      </details>
      <details>
        <summary>查看触发次数、占比和耗时</summary>
        <p>
          按收盘价判断。收复以曾跌破的完整样本为分母，从首次跌破开始计时。
          {summaries[0]?.repeat && "再次满足仅使用能判断是否重现的完整样本。"}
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
                milestones(program.paths, !!row.repeat).map(([key, label]) => {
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

export function RowPaths({
  row,
  program,
  activeWindow,
}: {
  row: { paths: Path[] };
  program: Context;
  activeWindow?: number;
}) {
  if (!row.paths.length) return null;
  return (
    <section className="row-paths">
      <h3>后续路径</h3>
      {row.paths.map((path, index) => (
        <details key={path.window} open={activeWindow == null ? index === 0 : path.window === activeWindow}>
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
            {path.status === "complete" && (
              <>
                <div>
                  <dt>次日开盘缺口</dt>
                  <dd>{percent(path.gap_pct, 2)}</dd>
                </div>
                <div>
                  <dt>次日开盘至期末</dt>
                  <dd>{percent(path.next_open_return_pct, 2)}</dd>
                </div>
                <div>
                  <dt>最大收盘回撤</dt>
                  <dd>{percent(path.max_drawdown_pct, 2)}</dd>
                </div>
                {program.benchmark && (
                  <>
                    <div>
                      <dt>{program.benchmark} 同期涨跌</dt>
                      <dd>{percent(path.benchmark_return_pct, 2)}</dd>
                    </div>
                    <div>
                      <dt>较基准超额</dt>
                      <dd>{points(path.excess_pct)}</dd>
                    </div>
                  </>
                )}
              </>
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
            {milestones(program.paths, "repeat_known" in path).map(([key, label]) => (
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
