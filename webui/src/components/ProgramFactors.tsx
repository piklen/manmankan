import { useState } from "react";
import type { ProgramResult, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";
import { barNames } from "../lib/program";
import { SAMPLE_LABELS } from "../lib/study";
import { points } from "./ProgramPaths";
import "../styles/program-factors.css";

type Options = NonNullable<ResearchProgram["analysis"]>["factors"];
type FactorReport = NonNullable<NonNullable<ProgramResult["analysis"]>["factors"]>;
type Result = FactorReport["results"][number];
type Period = Result["period"];

const periods = { all: "全期", train: "验证前", validation: "验证期", crossing: "跨界" };
const fieldLabels: Record<string, string> = barNames;

export function FactorEditor({ value, onChange, fields, capFields, windows }: {
  value: Options;
  onChange: (value: Options) => void;
  fields: string[];
  capFields: string[];
  windows: number[];
}) {
  const selected = value?.fields ?? [];
  const update = (patch: Partial<NonNullable<Options>>) => {
    if (value) onChange({ ...value, ...patch });
  };
  return (
    <section aria-label="因子验证设置">
      <div className="program-choices">
        <label>
          <input
            type="checkbox" checked={!!value}
            onChange={(e) => onChange(e.target.checked ? {
              fields: [], buckets: 5, min_members: 3, industry_neutral: false, pairs: false, daily: false,
            } : null)}
          />
          启用因子验证
        </label>
      </div>
      <p>比较同日入样成员的数值差异与后续涨跌。按因子值分组，核对每组的变化、样本量和每天相关性的稳定程度。</p>
      {value && <>
        <h3>数值字段 · 已选 {selected.length} / 32</h3>
        <p>可选择日线字段、指标、研究输入或数值计算步骤。表示条件成立与否的步骤不能用作因子。</p>
        <div className="program-choices">
          {[...new Set([...fields, ...selected])].map((name) => (
            <label key={name}>
              <input
                type="checkbox" aria-label={`验证因子 ${name}`} checked={selected.includes(name)}
                disabled={!selected.includes(name) && selected.length >= 32}
                onChange={(e) => update({
                  fields: e.target.checked ? [...selected, name] : selected.filter((field) => field !== name),
                })}
              />
              {name}{Object.hasOwn(fieldLabels, name) && ` · ${fieldLabels[name]}`}
              {!fields.includes(name) && "（已移除）"}
            </label>
          ))}
        </div>
        {windows.length > 0
          ? <p>沿用主事件的取样方式，观察后 {windows.join("、")} 个交易日的收盘变化。</p>
          : <p role="alert">请先为主事件设置观察窗口。</p>}
        <div className="program-settings factor-settings">
          <label>
            分组数（2–10）
            <input
              type="number" min={2} max={10} value={value.buckets || ""}
              onChange={(e) => update({ buckets: Number(e.target.value) })}
            />
          </label>
          <label>
            每日最少成员数
            <input
              type="number" min={3} max={10000} value={value.min_members || ""}
              onChange={(e) => update({ min_members: Number(e.target.value) })}
            />
          </label>
          <label>
            控制对数市值
            <select value={value.size_field ?? ""} onChange={(e) => update({ size_field: e.target.value || null })}>
              <option value="">不控制市值</option>
              {capFields.map((name) => <option key={name} value={name}>{name}</option>)}
              {value.size_field && !capFields.includes(value.size_field) &&
                <option value={value.size_field}>{value.size_field}（已移除）</option>}
            </select>
          </label>
          <label>
            因子验证起点
            <input
              type="date" value={value.validation_start ?? ""}
              onChange={(e) => update({ validation_start: e.target.value || null })}
            />
          </label>
        </div>
        <p>
          分组按当日可用成员数判断，相关系数按完整配对数判断，均需达到人数下限。并列值留在同组，允许空组。
          验证起点须为研究期内的交易日。留空时沿用参数实验的验证起点，均未设置时只看全期。
        </p>
        {capFields.length === 0 && <p>如需控制市值，请先添加总市值或流通市值指标。</p>}
        <div className="program-choices">
          <label>
            <input type="checkbox" checked={value.industry_neutral} onChange={(e) => update({ industry_neutral: e.target.checked })} />
            按行业去均值
          </label>
          <label>
            <input
              type="checkbox" checked={value.pairs} disabled={selected.length < 2 && !value.pairs}
              onChange={(e) => update({ pairs: e.target.checked })}
            />
            同时检查因子间相关
          </label>
          <label>
            <input type="checkbox" checked={value.daily} onChange={(e) => update({ daily: e.target.checked })} />
            逐日明细
          </label>
        </div>
        {(value.industry_neutral || value.size_field) &&
          <p>只调整因子值。缺少所选控制项的成员会单列，按行业去均值时也会单列当天行业内仅有一名有效成员的情况。</p>}
      </>}
    </section>
  );
}

function Stability({ row }: { row: Result }) {
  const stats = [["IC", row.ic], ["Rank IC", row.rank_ic], ["最高组 − 最低组", row.spread_pp]] as const;
  return (
    <section>
      <h3>{row.field} · 每日分布</h3>
      <p>IC 衡量因子与后续涨跌的线性相关，Rank IC 比较两者的排序。各日等权，IR 为日均值除以样本标准差，未年化。</p>
      <div className="table-scroll">
        <table aria-label="因子每日分布">
          <thead><tr><th>指标</th><th>均值</th><th>标准差</th><th>IR</th><th>正值日占比</th><th>有效日数</th></tr></thead>
          <tbody>
            {stats.map(([name, stat]) => {
              const fmt = stat === row.spread_pp ? points : (v: number | null) => number(v, 4);
              return (
                <tr key={name}>
                  <td>{name}</td><td>{fmt(stat.mean)}</td><td>{fmt(stat.std)}</td>
                  <td>{number(stat.ir, 3)}</td><td>{percent(stat.positive_ratio_pct, 2)}</td>
                  <td>{stat.days} / {row.dates}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!row.ic.days && <p>此时段没有可计算 IC 的日期。请核对当日完整配对数，以及因子值和后续涨跌是否有差异。</p>}
    </section>
  );
}

function Buckets({ row }: { row: Result }) {
  const max = Math.max(...row.buckets.map((b) => Math.abs(b.mean_return_pct ?? 0)));
  return (
    <section>
      <h3>{row.field} · 从低值组到高值组</h3>
      <p>
        各组先按当日完整成员统计，再对有效日取平均。两端差只比较同一天都有完整记录的最高组与最低组。
        因当天人数不足未分组 {number(row.too_few, 0)} 次，因数值相同未分组 {number(row.constant, 0)} 次。
      </p>
      <div className="table-scroll">
        <table aria-label="因子分组">
          <thead>
            <tr><th>组别</th><th>平均涨跌</th><th>上涨占比</th><th>有效日数</th><th>完整 / 入组</th><th>未到期 / 缺口</th></tr>
          </thead>
          <tbody>
            {row.buckets.map((bucket) => {
              const width = max ? 50 * (bucket.mean_return_pct ?? 0) / max : 0;
              return (
                <tr key={bucket.bucket}>
                  <td>第 {bucket.bucket} 组</td>
                  <td>
                    <div className="factor-mean">
                      <span aria-hidden="true">
                        <i style={{ left: `${50 + Math.min(0, width)}%`, width: `${Math.abs(width)}%` }} />
                      </span>
                      {percent(bucket.mean_return_pct, 2)}
                    </div>
                  </td>
                  <td>{percent(bucket.positive_ratio_pct, 2)}</td><td>{bucket.days}</td>
                  <td>{number(bucket.complete, 0)} / {number(bucket.assigned, 0)}</td>
                  <td>{number(bucket.pending, 0)} / {number(bucket.missing, 0)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Pairs({ report, row }: { report: FactorReport; row: Result }) {
  const pairs = report.correlations.filter((p) =>
    p.period === row.period && (p.left === row.field || p.right === row.field),
  );
  if (!pairs.length) return null;
  return (
    <section>
      <h3>{row.field} · 与其他因子的同日相关</h3>
      <p>在两项都可用的成员中计算。无需等待后续行情，分期只看事件日。两个因子排序相近时，可能包含重复信息。</p>
      <div className="table-scroll">
        <table aria-label="同日因子相关">
          <thead>
            <tr><th>对照因子</th><th>数值相关均值</th><th>秩相关均值</th><th>秩相关标准差</th><th>有效日数</th><th>共同可用 / 入样</th></tr>
          </thead>
          <tbody>
            {pairs.map((p) => {
              const other = p.left === row.field ? p.right : p.left;
              return (
                <tr key={other}>
                  <td className="factor-name">{other}</td>
                  <td>{number(p.pearson.mean, 4)}</td><td>{number(p.spearman.mean, 4)}</td>
                  <td>{number(p.spearman.std, 4)}</td><td>{p.spearman.days} / {p.dates}</td>
                  <td>{number(p.matched, 0)} / {number(p.events, 0)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Daily({ report, row }: { report: FactorReport; row: Result }) {
  const days = report.daily?.filter((d) => d.field === row.field && d.window === row.window &&
    (row.period === "all" || d.period === row.period));
  if (!days?.length) return null;
  return (
    <section>
      <h3>{row.field} · 逐日明细</h3>
      <p>各组列出平均涨跌及完整数 / 入组数。横线表示无法计算。</p>
      <div className="table-scroll">
        <table aria-label="因子逐日明细">
          <thead>
            <tr>
              <th>事件日</th><th>IC</th><th>Rank IC</th><th>两端差</th><th>完整 / 可用</th><th>未到期 / 缺口</th>
              {row.buckets.map((b) => <th key={b.bucket}>第 {b.bucket} 组</th>)}
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.date}>
                <td>{d.date}{report.validation_start && <small>{periods[d.period]}</small>}</td>
                <td>{number(d.ic, 4)}</td><td>{number(d.rank_ic, 4)}</td><td>{points(d.spread_pp)}</td>
                <td>{d.complete} / {d.usable}</td><td>{d.pending} / {d.missing}</td>
                {d.means_pct.map((mean, i) => <td key={i}>{percent(mean, 2)}<small>{d.counts[i]} / {d.assigned[i]}</small></td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function FactorResults({ report, program }: { report: FactorReport; program: ResearchProgram }) {
  const [windowIndex, setWindowIndex] = useState(0);
  const [field, setField] = useState("");
  const [period, setPeriod] = useState<Period>("all");
  const horizon = report.windows[windowIndex] ?? report.windows[0];
  const activePeriod = report.validation_start ? period : "all";
  const rows = report.results.filter((r) => r.window === horizon && r.period === activePeriod);
  const row = rows.find((r) => r.field === field) ?? rows[0];
  if (!row) return <p>暂无因子结果。</p>;
  const all = report.results.find((r) => r.window === horizon && r.field === row.field && r.period === "all");
  return (
    <section className="program-report" aria-label="因子验证结果">
      <div className="factor-filters">
        <label>
          观察窗口
          <select value={report.windows.indexOf(row.window)} onChange={(e) => setWindowIndex(Number(e.target.value))}>
            {report.windows.map((w, i) => <option key={w} value={i}>后 {w} 日</option>)}
          </select>
        </label>
        {report.validation_start && <label>
          统计时段
          <select value={activePeriod} onChange={(e) => setPeriod(e.target.value as Period)}>
            <option value="all">全期</option><option value="train">验证前</option><option value="validation">验证期</option>
          </select>
        </label>}
        <small>
          {SAMPLE_LABELS[program.sample_policy]} · 每日至少 {report.min_members} 名 · {report.buckets} 组
          {report.industry_neutral && " · 行业去均值"}
          {report.size_field && ` · 控制对数市值 ${report.size_field}`}
        </small>
      </div>
      <section>
        <h3>因子对照 · {periods[activePeriod]} · 后 {horizon} 日</h3>
        <p>点击因子名查看各组和每日分布。相关系数下方为有效日数，横线表示无法计算。</p>
        <div className="table-scroll">
          <table aria-label="因子对照">
            <thead>
              <tr><th>因子</th><th>IC 均值</th><th>Rank IC 均值</th><th>两端差均值</th><th>完整 / 可用</th><th>未到期 / 缺口</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.field} className={r === row ? "selected" : ""} onClick={() => setField(r.field)}>
                  <td><button type="button" className="small-link" aria-pressed={r === row}>{r.field}</button></td>
                  <td>{number(r.ic.mean, 4)}<small>{r.ic.days} 日</small></td>
                  <td>{number(r.rank_ic.mean, 4)}<small>{r.rank_ic.days} 日</small></td>
                  <td>{points(r.spread_pp.mean)}<small>{r.spread_pp.days} 日</small></td>
                  <td>{number(r.complete, 0)} / {number(r.usable, 0)}</td>
                  <td>{number(r.pending, 0)} / {number(r.missing, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p aria-live="polite">
          {row.field} 在 {row.dates} 个可入样日中共入样 {number(row.events, 0)} 次，
          因子缺失 {number(row.missing_factor, 0)} 次，控制项缺失 {number(row.missing_control, 0)} 次，
          行业内仅一名成员 {number(row.singleton, 0)} 次，可用 {number(row.usable, 0)} 次。
          {report.validation_start && all && `验证期从 ${report.validation_start} 开始。全期有 ${number(all.crossing, 0)} 次可用事件跨界，其中完整 ${number(all.crossing_complete, 0)} 次。跨界事件仅计入全期。`}
        </p>
      </section>
      <Stability row={row} />
      <Buckets row={row} />
      <Pairs report={report} row={row} />
      <Daily report={report} row={row} />
      {report.notes.map((note) => <p key={note}>{note}</p>)}
    </section>
  );
}
