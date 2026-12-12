import { useState } from "react";
import type { ProgramResult } from "../api/client";
import { number, percent } from "../lib/format";
import { points } from "./ProgramPaths";

type SweepResult = NonNullable<ProgramResult["sweep"]>;

export function parameters(values: Record<string, number>) {
  return Object.entries(values).map(([name, v]) => `${name} = ${v}`).join(" · ");
}

function Mean({ value, count }: { value: number | null; count: number }) {
  return <td>{percent(value, 2)}<small>{number(count, 0)} 次完整</small></td>;
}

export function ProgramTrials({ sweep, simulated }: { sweep: SweepResult; simulated: boolean }) {
  const { trials, validation_start: split } = sweep;
  const [index, setIndex] = useState(0);
  const windows = trials[0]?.windows ?? [];
  const horizon = windows[index]?.window;
  if (horizon == null) return null;
  const rows = sweep.sensitivity.filter((s) => s.window === horizon);
  return (
    <section className="program-report program-trials" aria-label="参数实验结果">
      <label>
        实验窗口
        <select value={index} onChange={(e) => setIndex(Number(e.target.value))}>
          {windows.map(({ window }, i) => <option key={window} value={i}>后 {window} 日</option>)}
        </select>
      </label>
      <section>
        <h3>{trials.length} 组参数 · 后 {horizon} 日</h3>
        <p>
          各组独立采样。新增与减少均相对第一组，按股票代码和事件日核对。平均涨跌从事件日收盘起算。
          {split && `验证期从 ${split} 开始。完整路径若跨过这一天，只计入全期。`}
          {simulated && "模拟净变化从次日开盘起算，仅计通过成交约束且扣除费用的完整样本。"}
        </p>
        <div className="table-scroll">
          <table aria-label="参数组合对照">
            <thead>
              <tr>
                <th>参数组合</th>
                <th>事件数</th>
                <th>全期平均涨跌</th>
                {split && <><th>验证前平均</th><th>验证期平均</th><th>跨界事件</th></>}
                {simulated && <th>全期模拟净变化</th>}
                {split && simulated && <><th>验证前净变化</th><th>验证期净变化</th></>}
                <th>上涨占比</th>
                <th>未到期 / 缺口</th>
                <th>截止日命中 / 可判断</th>
              </tr>
            </thead>
            <tbody>
              {trials.map((trial, i) => {
                const row = trial.windows[index];
                if (!row) return null;
                return (
                  <tr key={i} className={i === 0 ? "selected" : ""}>
                    <td>
                      <strong>{i === 0 ? "第 1 组 · 基准" : `第 ${i + 1} 组`}</strong>
                      <small>{parameters(trial.parameters)}</small>
                    </td>
                    <td>
                      {number(trial.events, 0)}
                      {i > 0 && <small>新增 {trial.added_events} · 减少 {trial.removed_events}</small>}
                    </td>
                    <Mean value={row.mean_return_pct} count={row.complete} />
                    {split && <>
                      <Mean value={row.train_mean_pct} count={row.train_count} />
                      <Mean value={row.validation_mean_pct} count={row.validation_count} />
                      <td>{row.crossing}</td>
                    </>}
                    {simulated && <Mean value={row.mean_net_pct} count={row.net_count} />}
                    {split && simulated && <>
                      <Mean value={row.train_net_pct} count={row.train_net_count} />
                      <Mean value={row.validation_net_pct} count={row.validation_net_count} />
                    </>}
                    <td>{percent(row.positive_ratio_pct)}</td>
                    <td>{row.pending} / {row.missing}</td>
                    <td>{trial.matched} / {trial.evaluated}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <h3>参数敏感性</h3>
        <p>保持其他参数相同，比较相邻取值的平均涨跌相差多少个百分点。只统计两边都有完整样本的配对。</p>
        <div className="table-scroll">
          <table aria-label="参数敏感性">
            <thead>
              <tr>
                <th>变化的参数</th><th>有效配对</th><th>平均绝对差</th><th>最大绝对差</th>
                {split && <><th>验证期配对</th><th>验证期平均绝对差</th></>}
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.parameter}>
                  <td>{s.parameter}</td>
                  <td>{s.pairs}</td>
                  <td>{points(s.mean_abs_change_pp)}</td>
                  <td>{points(s.max_abs_change_pp)}</td>
                  {split && <><td>{s.validation_pairs}</td><td>{points(s.validation_mean_abs_change_pp)}</td></>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </section>
  );
}
