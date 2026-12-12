import { useState } from "react";
import type { ProgramResult } from "../api/client";
import { percent } from "../lib/format";
import { groupingLabels } from "../lib/program";
import { points, ProgramPaths } from "./ProgramPaths";
import { ExecutionReport } from "./ProgramExecution";

type Report = NonNullable<ProgramResult["analysis"]>;
type Summary = ProgramResult["summaries"][number];

function WindowHead({ benchmark }: { benchmark: boolean }) {
  return (
    <>
      <th>完整 / 事件</th>
      <th>上涨 / 完整</th>
      <th>涨跌中位数</th>
      <th>平均涨跌</th>
      {benchmark && <th>平均超额</th>}
      <th>次日开盘至期末均值</th>
      <th>最大收盘回撤均值</th>
    </>
  );
}

function WindowStats({ row, benchmark }: { row?: Summary; benchmark: boolean }) {
  if (!row) return <td colSpan={benchmark ? 7 : 6}>无窗口数据</td>;
  return (
    <>
      <td>
        {row.complete} / {row.total}
      </td>
      <td>
        {row.positive} / {row.complete}
        <small>{percent(row.positive_ratio_pct)}</small>
      </td>
      <td>{percent(row.median_return_pct, 2)}</td>
      <td>{percent(row.mean_return_pct, 2)}</td>
      {benchmark && (
        <td>
          {points(row.excess.mean_pct)}
          <small>可核对 {row.excess.count} 次</small>
        </td>
      )}
      <td>
        {percent(row.next_open.mean_pct, 2)}
        <small>可核对 {row.next_open.count} 次</small>
      </td>
      <td>
        {percent(row.max_drawdown.mean_pct, 2)}
        <small>可核对 {row.max_drawdown.count} 次</small>
      </td>
    </>
  );
}

export function ProgramReport({ result, report }: { result: ProgramResult; report: Report }) {
  const { program, coverage, summaries } = result;
  const { comparisons, groups, common_summaries } = report;
  const [window, setWindow] = useState(summaries[0]?.window);
  const [rule, setRule] = useState<string>();
  const [group, setGroup] = useState<string>();
  const activeRule = comparisons.find(({ name }) => name === rule);
  const activeGroup = groups.find(({ name }) => name === group);
  const breakdown = program.analysis?.breakdown;
  const benchmark = Boolean(program.benchmark);
  const primary = { name: "主事件", coverage, summaries, overlap: null };
  const windowStats = (items: Summary[]) =>
    window && <WindowStats row={items.find((item) => item.window === window)} benchmark={benchmark} />;
  return (
    <section className="program-report" aria-label="研究对照">
      {summaries.length > 1 && (comparisons.length > 0 || groups.length > 0) && (
        <label>
          对照窗口
          <select value={window} onChange={(e) => setWindow(Number(e.target.value))}>
            {summaries.map((item) => (
              <option key={item.window} value={item.window}>
                后 {item.window} 日
              </option>
            ))}
          </select>
        </label>
      )}
      {comparisons.length > 0 && (
        <section>
          <h3>步骤独立对照{window && ` · 后 ${window} 日`}</h3>
          <p>
            各步骤单独采样。重合指截止日同时满足主事件和该步骤的股票。点击步骤可核对命中代码和完整统计。
          </p>
          <div className="table-scroll">
            <table aria-label="步骤独立对照">
              <thead>
                <tr>
                  <th>条件</th>
                  <th>截止日命中 / 可核对</th>
                  <th>与主事件重合</th>
                  <th>采样事件</th>
                  {window && <WindowHead benchmark={benchmark} />}
                  <th>截止日可核对 / 范围</th>
                  <th>历史成立 / 可核对股日</th>
                  <th>历史可核对 / 全部股日</th>
                </tr>
              </thead>
              <tbody>
                {[primary, ...comparisons].map(
                  ({ name, coverage: item, overlap, summaries: paths }, i) => (
                    <tr key={i} className={i && rule === name ? "selected" : ""}>
                      <td>
                        {i === 0 ? (
                          name
                        ) : (
                          <button
                            type="button"
                            aria-expanded={rule === name}
                            onClick={() => setRule(rule === name ? undefined : name)}
                          >
                            <strong>{name}</strong>
                          </button>
                        )}
                      </td>
                      <td>
                        {item.matched} / {item.evaluated}
                      </td>
                      <td>{overlap ?? "—"}</td>
                      <td>{item.events}</td>
                      {windowStats(paths)}
                      <td>
                        {item.evaluated} / {item.total}
                      </td>
                      <td>
                        {item.historical_matched} / {item.historical_evaluated}
                      </td>
                      <td>
                        {item.historical_evaluated} / {item.historical_total}
                      </td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
          {activeRule && (
            <section className="program-report-detail">
              <h3>
                {activeRule.name} · <code>{program.rules?.[activeRule.name]}</code>
              </h3>
              <p>截止日命中 {activeRule.coverage.matched} 只</p>
              <p className="program-codes">{activeRule.matched_codes?.join("、")}</p>
              <ProgramPaths
                program={program}
                summaries={activeRule.summaries}
                title="对照步骤的后续路径"
              />
              <ExecutionReport rows={activeRule.execution} options={program.execution} />
            </section>
          )}
        </section>
      )}
      {breakdown && (
        <section>
          <h3>
            主事件分组 ·{" "}
            {typeof breakdown === "string" ? groupingLabels[breakdown] : `按 ${breakdown.metric}`}
            {window && ` · 后 ${window} 日`}
          </h3>
          <p>主事件采样后按事件日分组。{window && groups.length > 0 && "点击组名查看全部观察窗口。"}</p>
          {groups.length ? (
            <div className="table-scroll">
              <table aria-label="主事件分组">
                <thead>
                  <tr>
                    <th>分组</th>
                    <th>事件 / 全部</th>
                    {window && <WindowHead benchmark={benchmark} />}
                  </tr>
                </thead>
                <tbody>
                  {groups.map(({ name, events, summaries: paths }) => (
                    <tr key={name} className={group === name ? "selected" : ""}>
                      <td>
                        {window ? (
                          <button
                            type="button"
                            aria-expanded={group === name}
                            onClick={() => setGroup(group === name ? undefined : name)}
                          >
                            <strong>{name}</strong>
                          </button>
                        ) : (
                          name
                        )}
                      </td>
                      <td>
                        {events} / {coverage.events}
                      </td>
                      {windowStats(paths)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>没有可分组的历史事件。</p>
          )}
          {activeGroup && (
            <div className="program-report-detail">
              <ProgramPaths
                program={program}
                summaries={activeGroup.summaries}
                title={`${activeGroup.name} · 后续路径`}
              />
              <ExecutionReport rows={activeGroup.execution} options={program.execution} />
            </div>
          )}
        </section>
      )}
      {program.analysis?.common_windows && (
        <section>
          <h3>
            共同完整样本 · {common_summaries[0]?.complete ?? 0} / {coverage.events} 次
          </h3>
          <p>只保留所有观察窗口都完整的主事件，让每一行对应同一批样本。</p>
          <ProgramPaths program={program} summaries={common_summaries} title="共同样本的后续路径" />
        </section>
      )}
    </section>
  );
}
