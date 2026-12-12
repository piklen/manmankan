import { Link } from "react-router-dom";
import type { ProgramResult, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";

type Options = NonNullable<ResearchProgram["analysis"]>["similar"];
type Report = NonNullable<NonNullable<ProgramResult["analysis"]>["similar"]>;
export function SimilarEditor({ value, fields, onChange }: {
  value: Options; fields: string[]; onChange: (value: Options) => void;
}) {
  function change(patch: Partial<NonNullable<Options>>) {
    if (value) onChange({ ...value, ...patch });
  }
  const scales = value?.fields ?? {};
  const selected = Object.keys(scales);
  return <section aria-label="相似案例设置">
    <div className="program-choices">
      <label><input type="checkbox" checked={!!value} onChange={e => onChange(e.target.checked ? {
        reference: "", mode: "history", window: 10, price_scale: 1, limit: 20, same_industry: false, one_per_symbol: false,
      } : null)} />启用相似案例</label>
    </div>
    <p>参照股使用截止日前的连续收盘变化。历史案例取自已入样的主事件，案例的后续窗口必须在参照区间开始前结束。</p>
    {value && <>
      <div className="program-settings">
        <label>参照股票代码
          <input value={value.reference} inputMode="numeric" placeholder="范围内六位代码" onChange={e => change({ reference: e.target.value.trim() })} />
        </label>
        <label>查找范围
          <select value={value.mode} onChange={e => change({ mode: e.target.value === "current" ? "current" : "history", one_per_symbol: false })}>
            <option value="history">历史入样事件</option><option value="current">同日其他命中股</option>
          </select>
        </label>
        <label>走势窗口（交易日）
          <input type="number" min={2} max={120} value={value.window || ""} onChange={e => change({ window: Number(e.target.value) })} />
        </label>
        <label>最多案例数
          <input type="number" min={1} max={200} value={value.limit || ""} onChange={e => change({ limit: Number(e.target.value) })} />
        </label>
        <label>价格尺度（百分点）
          <input type="number" step="any" value={value.price_scale || ""} onChange={e => change({ price_scale: Number(e.target.value) })} />
        </label>
        <label>相对成交量尺度（百分点）
          <input type="number" step="any" placeholder="留空不比较量" value={value.volume_scale ?? ""} onChange={e => change({ volume_scale: e.target.value ? Number(e.target.value) : null })} />
        </label>
        <label>距离上限
          <input type="number" step="any" placeholder="留空不限" value={value.max_distance ?? ""} onChange={e => change({ max_distance: e.target.value ? Number(e.target.value) : null })} />
        </label>
        <label>附加数值变量
          <select value="" onChange={e => e.target.value && change({ fields: { ...scales, [e.target.value]: 1 } })}>
            <option value="">添加变量</option>
            {fields.filter(f => !selected.includes(f)).map(f => <option key={f}>{f}</option>)}
          </select>
        </label>
        {selected.map(f => <label key={f}>{f} · 尺度
          <input type="number" step="any" value={scales[f] || ""} onChange={e => change({ fields: { ...scales, [f]: Number(e.target.value) } })} />
          <button type="button" className="small-link" onClick={() => change({ fields: Object.fromEntries(Object.entries(scales).filter(([k]) => k !== f)) })}>移除 {f}</button>
        </label>)}
      </div>
      <p>按各项差异除以尺度后求均方根。尺度越小，该项差异影响越大。价格比较每天的涨跌，量比较每天成交量相对窗口均量的变化。</p>
      <div className="program-choices">
        <label><input type="checkbox" checked={value.same_industry} onChange={e => change({ same_industry: e.target.checked })} />仅比较同行</label>
        {value.mode === "history" && <label><input type="checkbox" checked={value.one_per_symbol} onChange={e => change({ one_per_symbol: e.target.checked })} />每股只留最近似的一次</label>}
      </div>
    </>}
  </section>;
}

export function SimilarResults({ report }: { report: Report }) {
  const ref = report.reference;
  const keys = Object.keys(ref.fields);
  const volume = report.cases.some(c => c.volume_rmse_pp != null);
  return <section className="similar-results" aria-label="相似案例证据">
    <h3>参照 · {ref.name} {ref.symbol} · {ref.start_date} 至 {ref.date}</h3>
    <p>候选 {report.candidates} · 区间重叠 {report.excluded_time} · 非同行 {report.excluded_industry} · 行业未知 {report.missing_industry} · 数据缺口 {report.missing_values}</p>
    <p>可比较 {report.comparable} · 距离内 {report.within_distance} 次，涉及 {report.distinct_symbols} 只 · 展示 {report.returned} 次{report.truncated && "（已截取）"}</p>
    {report.notes.map(note => <p key={note}>{note}</p>)}
    {report.windows.map(w => <p key={w.window}>
      后 {w.window} 日 · 完整 {w.complete} 次 · 缺口 {w.missing} · 上涨 {w.positive} · 持平 {w.flat} · 下跌 {w.negative} · 中位 {percent(w.median_return_pct, 2)} · 均值 {percent(w.mean_return_pct, 2)}
    </p>)}
    {report.cases.length ? <div className="table-scroll">
      <table aria-label="按距离排列的相似案例">
        <thead><tr>
          <th>案例</th><th>窗口截止</th><th>距离</th><th>涨跌偏差（百分点）</th>
          {volume && <th>相对量偏差（百分点）</th>}
          {keys.map(k => <th key={k}>{k}<small>参照 {number(ref.fields[k], 4)}</small></th>)}
          {report.windows.map(w => <th key={w.window}>后 {w.window} 日</th>)}
        </tr></thead>
        <tbody>{report.cases.map(item => <tr key={item.symbol + item.date}>
          <td><Link to={`/stock/${item.symbol}?date=${item.date}`}>{item.name || item.symbol}</Link><small>{item.symbol} · {item.industry || "未分类"}</small></td>
          <td>{item.date}<small>自 {item.start_date}</small></td>
          <td>{number(item.distance, 4)}</td><td>{number(item.price_rmse_pp, 4)}</td>
          {volume && <td>{number(item.volume_rmse_pp, 4)}</td>}
          {keys.map(k => <td key={k}>{number(item.fields[k], 4)}<small>差 {number(item.field_deltas[k], 4)}</small></td>)}
          {item.outcomes.map(o => <td key={o.window}>{o.status === "missing" ? "有缺口" : percent(o.return_pct, 2)}</td>)}
        </tr>)}</tbody>
      </table>
    </div> : <p>没有可展示的案例。请核对研究区间、数据覆盖和距离上限。</p>}
  </section>;
}
