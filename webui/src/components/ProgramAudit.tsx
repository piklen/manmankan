import { ArrowDown, ArrowUp, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ProgramResult, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";
import { pathLabels, points } from "./ProgramPaths";
import { ProgramReadings } from "./ProgramReadings";
import "../styles/program-audit.css";

type Option = NonNullable<ResearchProgram["analysis"]>["audit"];
type Audit = NonNullable<Option>;
type Trace = NonNullable<Audit["trace"]>;
type Mode = Trace["mode"];
type Report = NonNullable<NonNullable<ProgramResult["analysis"]>["audit"]>;
type Page = NonNullable<Report["trace"]>;
type Row = Page["rows"][number];
type WindowStats = Report["overall"]["windows"][number];

const modes = { standalone: "单独加入", funnel: "依次加入", marginal: "只差这一项" };
const modeHint = {
  standalone: "每一项都从同一批基础事件开始。看单独加上它会改变多少。",
  funnel: "按设定的顺序逐步加入。上一步明确通过的股票日才进入下一步。",
  marginal: "先要求其余条件全部成立，再加入这一项。剔除数就是只差这一项的股票日数。",
};
const statuses = { kept: "保留", removed: "剔除", unknown: "未知", unselected: "基础未入样", unreached: "未进入此步" };
const outcomes = { positive: "上涨", flat: "持平", negative: "下跌", pending: "未到期", missing: "有缺口" };
const optionList = (choices: Record<string, string>) =>
  Object.entries(choices).map(([value, title]) => <option value={value} key={value}>{title}</option>);

export function auditError(value: Option, rules: string[], windows: number[]): string | null {
  if (!value) return null;
  if (!value.rules.length || value.rules.length > 32) return "请选择 1 至 32 个返回成立或不成立的命名步骤。";
  const stale = value.rules.find(name => !rules.includes(name));
  if (stale != null) return `「${stale}」已不在命名步骤中，请移除或恢复该步骤。`;
  const trace = value.trace;
  if (!trace) return null;
  if (trace.rule && !value.rules.includes(trace.rule)) return "追溯条件应在已选步骤中。";
  if (trace.window && !windows.includes(trace.window)) return "追溯窗口已不在后续观察窗口中，请重新选择。";
  if (trace.outcome && !trace.window) return "按结果查反例需先指定一个追溯窗口。";
  if (trace.status === "unselected" && !trace.codes?.length) return "排查未入样原因时请指定股票代码。";
  if ((trace.codes?.length ?? 0) > 50) return "一次最多追溯 50 个股票代码。";
  if (trace.codes?.some(code => !/^(?:sh|sz|SH|SZ)?\d{6}$/.test(code))) return "请核对追溯代码，使用六位数字。";
  if ((trace.dates?.length ?? 0) > 1260) return "一次最多指定 1260 个交易日。";
  if (trace.dates?.some(date => !/^\d{4}-\d{2}-\d{2}$/.test(date))) return "交易日请用 YYYY-MM-DD 格式。";
  if (!Number.isInteger(trace.limit) || trace.limit < 1 || trace.limit > 500) return "每页请填 1 至 500 条。";
  if (!Number.isInteger(trace.offset) || trace.offset < 0 || trace.offset > 12600000) return "跳过条数应在 0 至 12,600,000 之间。";
  return null;
}

function TraceList({ values = [], placeholder, edit }: {
  values?: string[]; placeholder: string; edit: (values: string[]) => void;
}) {
  // 保留尚在输入的分隔符，重新导入程序时直接采用外部数组。
  const [draft, setDraft] = useState<{ raw: string; parsed: string[] }>();
  return <input placeholder={placeholder} value={draft?.parsed === values ? draft.raw : values.join(", ")}
    onChange={({ target: { value: raw } }) => {
      const parsed = raw.split(/[,，、\s]+/).filter(Boolean);
      setDraft({ raw, parsed });
      edit(parsed);
    }} />;
}

function TraceEditor({ trace, selected, windows, edit }: {
  trace: Trace; selected: string[]; windows: number[]; edit: (trace: Trace) => void;
}) {
  const unselected = trace.status === "unselected";
  const patch = (part: Partial<Trace>) => edit({ ...trace, offset: 0, ...part });
  return <>
    <p>留空只看基础样本。指定代码可查范围外、条件未满足或采样跳过的原因。多个值用逗号分隔。</p>
    <div className="program-settings">
      <label className="audit-wide">股票代码（选填）
        <TraceList values={trace.codes} placeholder="最多 50 只 · 保留前导零" edit={codes => patch({ codes })} />
      </label>
      <label className="audit-wide">交易日（选填）
        <TraceList values={trace.dates} placeholder="研究区间内的 YYYY-MM-DD" edit={dates => patch({ dates })} />
      </label>
      <label>追溯条件
        <select value={trace.rule ?? ""} onChange={({ target }) => patch({
          rule: target.value || null, mode: target.value ? trace.mode : "standalone",
        })}>
          <option value="">整体 · 全部条件</option>
          {selected.map(name => <option key={name}>{name}</option>)}
        </select>
      </label>
      <label>追溯视角
        <select disabled={!trace.rule} value={trace.rule ? trace.mode : ""}
          onChange={({ target }) => patch({ mode: target.value as Mode })}>
          {!trace.rule && <option value="">整体</option>}
          {optionList(modes)}
        </select>
      </label>
      <label>追溯分组
        <select value={trace.status} onChange={({ target }) => patch({
          status: target.value as Trace["status"],
          ...(target.value === "unselected" && { outcome: null, window: null }),
        })}>
          <option value="all">全部</option>
          {optionList({ kept: statuses.kept, removed: statuses.removed, unknown: statuses.unknown })}
          <option value="unselected">基础未入样（需代码）</option>
        </select>
      </label>
      <label>追溯窗口
        <select value={trace.window ?? ""} disabled={(unselected || !windows.length) && !trace.window}
          onChange={({ target }) => patch({ window: Number(target.value) || null, ...(!target.value && { outcome: null }) })}>
          <option value="">{!unselected && windows.length ? "全部窗口" : "无窗口"}</option>
          {trace.window && !windows.includes(trace.window) && <option value={trace.window}>已移除 · {trace.window} 日</option>}
          {windows.map(n => <option key={n} value={n}>后 {n} 日</option>)}
        </select>
      </label>
      <label className="audit-wide">按后续结果查反例
        <select disabled={unselected || !trace.window} value={trace.outcome ?? ""}
          onChange={({ target }) => patch({ outcome: (target.value || null) as Trace["outcome"] })}>
          <option value="">{trace.window ? "不限结果" : "先选择一个追溯窗口"}</option>
          {optionList(outcomes)}
        </select>
      </label>
      <label>跳过条数
        <input type="number" min={0} max={12600000} value={trace.offset || ""} placeholder="0"
          onChange={({ target }) => patch({ offset: Number(target.value) })} />
      </label>
      <label>每页条数
        <input type="number" min={1} max={500} value={trace.limit || ""}
          onChange={({ target }) => patch({ limit: Number(target.value) })} />
      </label>
    </div>
    <p>例如选择“剔除”与“上涨”，查看被剔除后收盘上涨的历史样本。追溯筛选仅改变明细，统计分母不变。</p>
  </>;
}

export function AuditEditor({ value, onChange, rules, windows }: {
  value: Option; onChange: (value: Option) => void; rules: string[]; windows: number[];
}) {
  const selected = value?.rules ?? [];
  const candidates = [...new Set(rules.filter(Boolean))];
  const error = auditError(value, rules, windows);
  function update(next: string[]) {
    if (!value) return;
    const trace = value.trace;
    onChange({ ...value, rules: next, trace: trace && {
      ...trace, offset: 0, ...(trace.rule && !next.includes(trace.rule) && { rule: null, mode: "standalone" }),
    } });
  }
  function move(name: string, index: number) {
    const next = selected.filter(other => other !== name);
    next.splice(index, 0, name);
    update(next);
  }
  const remove = (name: string) => update(selected.filter(other => other !== name));
  return <section className="audit-editor" aria-label="条件贡献设置">
    <div className="program-choices">
      <label><input type="checkbox" checked={!!value} onChange={({ target }) =>
        onChange(target.checked ? { rules: [], detail: "all", pairs: false } : null)} />核对条件贡献</label>
    </div>
    <p>先用基础事件固定一批股票日，再看附加条件改变了哪些样本。要比较的条件请留在命名步骤里，避免提前写入事件。</p>
    {value && <>
      <h3>按顺序勾选条件 · 已选 {selected.length} / 32</h3>
      {candidates.length > 0 ? <div className="program-choices">
        {candidates.map(name => <label key={name}>
          <input type="checkbox" checked={selected.includes(name)}
            disabled={selected.length >= 32 && !selected.includes(name)}
            onChange={({ target }) => target.checked ? update([...selected, name]) : remove(name)} />
          {name}
        </label>)}
      </div> : <p>先在公式区添加命名步骤，例如收盘价与开盘价的比较。</p>}
      {selected.length > 0 && <ol className="audit-order" aria-label="依次加入的顺序">
        {selected.map((name, index) => <li key={name}>
          <span>{index + 1}. {name}</span>
          <button type="button" aria-label={`上移${name}`} className="icon-button" disabled={!index}
            onClick={() => move(name, index - 1)}><ArrowUp size={16} /></button>
          <button type="button" aria-label={`下移${name}`} className="icon-button" disabled={index === selected.length - 1}
            onClick={() => move(name, index + 1)}><ArrowDown size={16} /></button>
          <button type="button" aria-label={`移除条件${name}`} className="icon-button"
            onClick={() => remove(name)}><X size={16} /></button>
        </li>)}
      </ol>}
      {windows.length > 0 ? <div className="program-settings">
        <label className="audit-wide">逐项窗口统计
          <select value={value.detail} onChange={({ target }) => onChange({ ...value, detail: target.value as Audit["detail"] })}>
            <option value="all">全部视角</option>
            {optionList(modes)}
            <option value="counts">仅列计数，保留整体窗口</option>
          </select>
        </label>
      </div> : <p>当前只统计股票日数量。添加后续观察窗口后可比较上涨占比和收盘涨跌。</p>}
      <div className="program-choices">
        <label><input type="checkbox" checked={value.pairs}
          onChange={({ target }) => onChange({ ...value, pairs: target.checked })} />两两比较重复剔除</label>
        <label><input type="checkbox" checked={!!value.trace}
          onChange={({ target }) => onChange({ ...value, trace: target.checked ?
            { mode: "standalone", status: "all", offset: 0, limit: 25 } : null })} />查反例与未入样原因</label>
      </div>
      {value.trace && <TraceEditor trace={value.trace} windows={windows} selected={selected}
        edit={trace => onChange({ ...value, trace })} />}
      {error && <p role="alert">{error}</p>}
    </>}
  </section>;
}

function GroupDetails({ stats }: { stats: WindowStats }) {
  const groups = { known: "可判断原池", kept: "保留", removed: "剔除", unknown: "未知" };
  return <>
    <p>保留组减去可判断原池 · 上涨占比变化 {points(stats.positive_delta_pp)} · 平均涨跌变化 {points(stats.mean_delta_pp)}
      {" "}· 中位数变化 {points(stats.median_delta_pp)}</p>
    <div className="table-scroll">
      <table aria-label="分组完整样本">
        <thead><tr>
          <th>分组</th><th>上涨 / 完整</th><th>上涨占比</th><th>平均涨跌</th><th>涨跌中位数</th><th>未到期</th><th>有缺口</th>
        </tr></thead>
        <tbody>{(Object.keys(groups) as (keyof typeof groups)[]).map(group => {
          const row = stats[group];
          return <tr key={group}>
            <td>{groups[group]}</td><td>{number(row.positive)} / {number(row.complete)}</td>
            <td>{percent(row.positive_ratio_pct, 2)}</td><td>{percent(row.mean_return_pct, 2)}</td>
            <td>{percent(row.median_return_pct, 2)}</td><td>{number(row.pending)}</td><td>{number(row.missing)}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <p>可判断原池包括保留和剔除。涨跌从事件日收盘起算，仅统计有完整行情的股票日。没有完整分母时显示“—”。</p>
  </>;
}

function PairTable({ pairs }: Pick<Report, "pairs">) {
  return <details className="audit-pairs">
    <summary>查看重复剔除 · {pairs.length} 对条件</summary>
    <p>仅看两项都能判断的股票日。重合率为同时剔除数除以至少一项剔除的数量。</p>
    <div className="table-scroll">
      <table aria-label="两两剔除重合">
        <thead><tr>
          <th>条件一 / 二</th><th>同时剔除</th><th>重合率</th><th>仅条件一剔除</th><th>仅条件二剔除</th>
          <th>均保留</th><th>可判断</th><th>未知</th>
        </tr></thead>
        <tbody>{pairs.map(pair => <tr key={pair.left + "/" + pair.right}>
          <td>{pair.left}<small>{pair.right}</small></td>
          <td>{number(pair.both_removed)}</td><td>{percent(pair.overlap_pct, 2)}</td>
          <td>{number(pair.only_left_removed)}</td><td>{number(pair.only_right_removed)}</td>
          <td>{number(pair.both_kept)}</td><td>{number(pair.known)}</td><td>{number(pair.unknown)}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </details>;
}

function Evidence({ row, program }: { row: Row; program: ResearchProgram }) {
  const peers = Object.entries(row.peer_counts);
  const matched = !row.in_scope ? "未评估" : row.matched == null ? "未知" : row.matched ? "成立" : "不成立";
  return <section className="program-proof" aria-label="追溯证据">
    <header>
      <h3>{row.date} · {row.symbol} {row.name} {row.industry} · {statuses[row.status]}</h3>
      <Link to={`/stock/${row.symbol}?date=${row.date}`}>查看当日日线</Link>
    </header>
    <p>{row.in_scope ? "范围内" : "范围外"} · {row.eligible ? "在入样日期内" : "不在入样日期内"}
      {" "}· 基础事件{matched} · {row.sampled ? "已入样" : "未入样"}{row.reason && ` · ${row.reason}`}</p>
    {row.in_scope && <>
      <p>基础事件 · <code>{program.event}</code></p>
      <p>全部附加条件中，未通过 · {row.failed.join("、") || "无"}　未知 · {row.unknown.join("、") || "无"}</p>
      <div>
        <section>
          <h3>当日分项</h3>
          <ProgramReadings row={row} program={program} />
        </section>
        <section>
          {row.windows.length > 0 && <>
            <h3>各窗口收盘涨跌</h3>
            <dl>{row.windows.map(path => <div key={path.window}>
              <dt>后 {path.window} 日</dt>
              <dd>{path.status === "complete" ? percent(path.return_pct, 2) : pathLabels[path.status]}</dd>
            </div>)}</dl>
          </>}
          {peers.length > 0 && <>
            <h3>有效同行数</h3>
            <dl>{peers.map(([key, count]) => <div key={key}><dt>{key}</dt><dd>{number(count)}</dd></div>)}</dl>
          </>}
        </section>
      </div>
    </>}
  </section>;
}

function TraceResults({ page, program }: { page: Page; program: ResearchProgram }) {
  const [focus, setFocus] = useState(0);
  const query = program.analysis?.audit?.trace;
  const context = [
    query?.rule ? `${query.rule} · ${modes[query.mode]}` : "整体 · 全部条件",
    query?.status && query.status !== "all" ? statuses[query.status] : "全部分组",
    query?.window && `后 ${query.window} 日`,
    query?.outcome && outcomes[query.outcome],
  ].filter(Boolean);
  const { rows, offset, total } = page;
  const active = rows[focus] ?? rows[0];
  return <section aria-label="反例与逐股追溯" className="audit-trace">
    <h3>反例与逐股追溯 · {number(total)} 条</h3>
    <p>{context.join(" · ")}。以下是运行时指定的查询，切换上方统计视角不会改变明细。</p>
    {page.truncated && <p>
      {rows.length > 0 ? `本页第 ${number(offset + 1)} 至 ${number(offset + rows.length)} 条。` : "当前页没有记录。"}
      {offset + rows.length < total ? `将“跳过条数”设为 ${offset + rows.length} 后重跑可查下一页。` : "将“跳过条数”设为 0 后重跑可回到首页。"}
    </p>}
    {!total && <p>没有符合追溯条件的股票日。可调整追溯日期、代码或后续结果后重跑。</p>}
    {active && <>
      <div className="table-scroll">
        <table aria-label="追溯名单">
          <thead><tr>
            <th>代码 · 查看证据</th><th>交易日</th><th>分组</th><th>原因 / 未通过</th><th>未知条件</th><th>后续收盘涨跌</th>
          </tr></thead>
          <tbody>{rows.map((row, index) => <tr key={row.date + row.symbol} className={row === active ? "selected" : ""}
            onClick={() => setFocus(index)}>
            <td><button type="button" className="small-link" aria-pressed={row === active}
              aria-label={`查看 ${row.symbol} ${row.date} 的证据`}>{row.symbol}</button><small>{row.name}</small></td>
            <td>{row.date}</td><td>{statuses[row.status]}</td>
            <td className="program-reason">{row.reason || row.failed.join("、") || "—"}</td>
            <td className="program-reason">{row.unknown.join("、") || "—"}</td>
            <td>{row.windows.map(path => `${path.window} 日 ${path.status === "complete"
              ? percent(path.return_pct, 2) : pathLabels[path.status]}`).join(" · ") || "—"}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <Evidence row={active} program={program} />
    </>}
  </section>;
}

export function AuditResults({ report, program }: { report: Report; program: ResearchProgram }) {
  const { overall, rules } = report;
  const detail = program.analysis?.audit?.detail;
  const [mode, setMode] = useState<Mode>(detail && detail !== "counts" && detail !== "all" ? detail : "standalone");
  const [windowDays, setWindow] = useState<number>();
  const [chosen, setChosen] = useState<string>();
  const days = overall.windows.find(row => row.window === windowDays)?.window ?? overall.windows[0]?.window;
  const rule = rules.find(row => row.name === chosen);
  const entries = [
    { name: undefined, data: overall },
    ...rules.map(row => ({ name: row.name, data: row[mode] })),
  ];
  const selected = (rule?.[mode] ?? overall).windows.find(row => row.window === days);
  return <div className="program-report audit-report">
    <section aria-label="条件贡献对照">
      <h3>基础入样 {number(overall.total)} 个股票日 · 同时通过 {number(overall.kept)} 个</h3>
      <p>整体逐项核对所有条件。任一项未知就单列，均可判断时才计入保留或剔除。</p>
      <div className="audit-controls">
        <label>逐项视角
          <select value={mode} onChange={({ target }) => setMode(target.value as Mode)}>{optionList(modes)}</select>
        </label>
        {days != null && <label>统计窗口
          <select value={days} onChange={({ target }) => setWindow(Number(target.value))}>
            {overall.windows.map(row => <option key={row.window} value={row.window}>后 {row.window} 日</option>)}
          </select>
        </label>}
      </div>
      <p>{modeHint[mode]} 点击条件名查看分组明细。</p>
      <div className="table-scroll">
        <table aria-label="条件贡献">
          <thead><tr>
            <th>审查条件</th><th>进入</th><th>保留</th><th>剔除</th><th>未知</th>
            {days != null && <><th>上涨占比变化</th><th>平均涨跌变化</th></>}
          </tr></thead>
          <tbody>{entries.map(({ name, data }) => {
            const stats = data.windows.find(row => row.window === days);
            const active = rule?.name === name;
            return <tr key={name ?? ""} className={active ? "selected" : ""} onClick={() => setChosen(name)}>
              <td><button type="button" className="small-link" aria-pressed={active}>{name ?? "整体"}</button></td>
              <td>{number(data.total)}</td><td>{number(data.kept)}</td><td>{number(data.removed)}</td><td>{number(data.unknown)}</td>
              {days != null && (stats ? <>
                <td>{points(stats.positive_delta_pp)}</td><td>{points(stats.mean_delta_pp)}</td>
              </> : <td colSpan={2}>仅计数</td>)}
            </tr>;
          })}</tbody>
        </table>
      </div>
      <div className="program-report-detail">
        <h3>{rule ? `${rule.name} · ${modes[mode]}` : "整体 · 全部条件"}{selected && ` · 后 ${selected.window} 日`}</h3>
        {rule && program.rules && Object.hasOwn(program.rules, rule.name) && <p><code>{program.rules[rule.name]}</code></p>}
        {selected ? <GroupDetails stats={selected} /> : <p>{days != null
          ? "该视角只返回计数。请在逐项窗口统计中选择这个视角后重跑。"
          : "未设置后续观察窗口，仅展示计数。"}</p>}
      </div>
      {report.pairs.length > 0 && <PairTable pairs={report.pairs} />}
    </section>
    {report.trace && <TraceResults page={report.trace} program={program} />}
  </div>;
}
