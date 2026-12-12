import type { ProgramResult, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";

type Options = NonNullable<ResearchProgram["analysis"]>["segments"];
type Report = NonNullable<NonNullable<ProgramResult["analysis"]>["segments"]>;

export function SegmentEditor({ value, rules, onChange }: {
  value: Options; rules: string[]; onChange: (next: Options) => void;
}) {
  return <section aria-label="风格与题材设置">
    <div className="program-choices">
      <label><input type="checkbox" checked={!!value} onChange={e => onChange(e.target.checked ? {
        groups: {}, window: 1, daily: false, overlaps: false,
      } : null)} />核对风格与题材</label>
    </div>
    <p>用返回成立或不成立的步骤定义分组，允许一只股票同时属于多组。带来源和生效日期的题材或产业链名单可以通过程序 JSON 导入。</p>
    {value && <>
      <div className="program-settings">
        <label>添加分组步骤
          <select value="" onChange={e => {
            const rule = e.target.value;
            if (rule) onChange({ ...value, groups: { ...value.groups, [rule]: { rule } } });
          }}>
            <option value="">{rules.length ? "选择步骤" : "请先在上方添加计算步骤"}</option>
            {rules.filter(r => r && !Object.hasOwn(value.groups, r)).map(r => <option key={r}>{r}</option>)}
          </select>
        </label>
        <label>滚动窗口（交易日）
          <input type="number" min={1} max={120} value={value.window || ""}
            onChange={e => onChange({ ...value, window: Number(e.target.value) })} />
        </label>
      </div>
      {Object.entries(value.groups).map(([name, group]) => <p key={name}>
        <strong>{name}</strong> · {group.rule ?? `${group.source} · ${group.members?.length} 条成员记录`}{" "}
        <button className="small-link" type="button" onClick={() => onChange({
          ...value, groups: Object.fromEntries(Object.entries(value.groups).filter(([key]) => key !== name)),
        })}>移除 {name}</button>
      </p>)}
      <div className="program-choices">
        <label><input type="checkbox" checked={value.overlaps}
          onChange={e => onChange({ ...value, overlaps: e.target.checked })} />核对组间重叠</label>
        <label><input type="checkbox" checked={value.daily}
          onChange={e => onChange({ ...value, daily: e.target.checked })} />下载结果中保留逐日明细</label>
      </div>
    </>}
  </section>;
}

const pp = (v: number | null) => v == null ? "—" : number(v, 2) + " 个百分点";

export function SegmentResults({ report }: { report: Report }) {
  return <section className="similar-results" aria-label="风格与题材证据">
    <h3>截止 {report.as_of} · 过去 {report.window} 日变化</h3>
    <p>全范围 {report.scope.total} 只 · 完整 {report.scope.available} 只 · 中位涨跌 {percent(report.scope.median_return_pct)} · 上涨占比 {percent(report.scope.positive_pct)}</p>
    <div className="table-scroll">
      <table aria-label="各组变化与扩散">
        <thead><tr><th>分组</th><th>命中 / 可判断</th><th>行情完整 / 成员</th><th>成员未知</th>
          <th>中位涨跌</th><th>相对原范围</th><th>上涨占比</th><th>同批占比变化</th><th>高于原范围天数</th></tr></thead>
        <tbody>{report.groups.map(({ name, latest: s, source, rule, stronger_days, valid_days }) =>
          <tr key={name}>
            <td>{name}<small>{rule ?? source}</small></td><td>{s.matched} / {s.evaluated}</td>
            <td>{s.available} / {s.total}</td><td>{s.unknown}</td>
            <td>{percent(s.median_return_pct)}</td><td>{pp(s.relative_pp)}</td>
            <td>{percent(s.positive_pct)}</td><td>{pp(s.breadth_delta_pp)}<small>同批 {s.paired} 只</small></td>
            <td>{stronger_days} / {valid_days}</td>
          </tr>)}</tbody>
      </table>
    </div>
    {!!report.overlaps?.length && <details className="program-options">
      <summary>截止日组间重叠</summary>
      {report.overlaps.map((r, i) => <p key={i}>{r.left} 与 {r.right} · 交集 {r.intersection} 只 · 并集 {r.union} 只 · 共同可判定 {r.known} 只</p>)}
    </details>}
    {report.notes.map(note => <p key={note}>{note}</p>)}
  </section>;
}
