import { useState } from "react";
import { Link } from "react-router-dom";
import type { ProgramResult, ResearchProgram } from "../api/client";
import { number, percent } from "../lib/format";
import { barNames } from "../lib/program";
import { parseCodes } from "../lib/study";
import { points } from "./ProgramPaths";
import "../styles/program-profiles.css";

type Options = NonNullable<ResearchProgram["analysis"]>["profiles"];
type Report = NonNullable<NonNullable<ProgramResult["analysis"]>["profiles"]>;
type Row = Report["rows"][number];
type Period = Row["windows"][number];
type Position = Row["columns"][string]["scope"];
type Group = Report["scope"];

const defaults = {
  windows: [5, 20, 60], offset: 0, limit: 20, details: true, swings: false, industries: false,
};
const flags = { details: "动能与量价", swings: "收盘波段", industries: "行业扩散" } as const;
const bars: Record<string, string> = barNames;
const label = (name: string) => Object.hasOwn(bars, name) ? bars[name] : name;

// 标准化后立即更新研究程序，编辑中保留末尾分隔符和未输入完整的代码。
function Values({ title, values, placeholder, edit }: {
  title: string; values: (string | number)[]; placeholder: string; edit: (tokens: string[]) => void;
}) {
  const [raw, setRaw] = useState<string>();
  return <label className="program-wide">{title}
    <input value={raw ?? values.join(", ")} placeholder={placeholder} onBlur={() => setRaw(undefined)}
      onChange={({ target }) => {
        setRaw(target.value);
        edit(parseCodes(target.value.replaceAll("、", ",")));
      }} />
  </label>;
}

export function ProfileEditor({ value, onChange, fields }: {
  value: Options; onChange: (next: Options) => void; fields: string[];
}) {
  const options = { ...defaults, ...value };
  const columns = options.columns ?? [];
  const set = (changes: Partial<NonNullable<Options>>) => onChange({ ...options, ...changes });
  const invalid = options.windows.length < 1 || options.windows.length > 8 ||
    options.windows.some((n) => !Number.isInteger(n) || n < 1 || n > 252);
  return <section className="profile-editor">
    <div className="program-choices">
      <label>
        <input type="checkbox" checked={!!value}
          onChange={(e) => onChange(e.target.checked ? defaults : null)} />
        开启走势与同行对比
      </label>
    </div>
    <p>默认查看截止日命中的股票。指定展示代码也能核对未命中者，排名和行业统计始终使用原研究范围。</p>
    {value && <>
      <div className="program-settings">
        <Values title="展示代码" values={options.codes ?? []} placeholder="留空看命中，多个六位代码用逗号分隔"
          edit={(codes) => set({ codes })} />
        <label>参照代码
          <input value={options.reference ?? ""} placeholder="范围内六位代码" inputMode="numeric"
            onChange={(e) => set({ reference: e.target.value.trim() || null })} />
        </label>
        <Values title="回看窗口" values={options.windows} placeholder="交易日数，用逗号分隔"
          edit={(tokens) => set({ windows: tokens.map(Number) })} />
        <label>起始偏移
          <input type="number" min={0} max={10000} value={options.offset}
            onChange={(e) => set({ offset: Number(e.target.value) })} />
        </label>
        <label>每页数量
          <input type="number" min={1} max={200} value={options.limit || ""}
            onChange={(e) => set({ limit: Number(e.target.value) })} />
        </label>
      </div>
      <p>回看 1 至 252 个交易日，最多填 8 个窗口。起始偏移是跳过的股票数，每页 1 至 200 只，参照股另列。</p>
      {invalid && <p role="alert">请填写 1 至 8 个窗口，每个为 1 至 252 的整数。</p>}
      {[...options.codes ?? [], options.reference].some((code) => code && !/^\d{6}$/.test(code)) &&
        <p role="alert">请核对展示代码与参照代码，均为六位数字。</p>}
      <div className="program-choices">
        {(Object.keys(flags) as (keyof typeof flags)[]).map((key) =>
          <label key={key}>
            <input type="checkbox" checked={options[key]} onChange={(e) => set({ [key]: e.target.checked })} />
            {flags[key]}
          </label>
        )}
      </div>
      {options.swings && <p>收盘波段沿用研究程序中的反向幅度。转折发生日与确认日分开列出。</p>}
      <h3>附加对比列</h3>
      <p>可选日线、指标或数值步骤，最多 32 列。只返回是或否的条件不能用于数值排名。</p>
      <div className="program-choices">
        {Array.from(new Set([...fields, ...columns]), (name) =>
          <label key={name}>
            <input type="checkbox" checked={columns.includes(name)}
              disabled={columns.length >= 32 && !columns.includes(name)}
              onChange={(e) => set({ columns: e.target.checked ? [...columns, name] : columns.filter((x) => x !== name) })} />
            {label(name)}{!fields.includes(name) && "（已移除）"}
          </label>
        )}
      </div>
    </>}
  </section>;
}

const state = (row: Row) => !row.in_scope ? "范围外"
  : row.matched == null ? "条件未知" : row.matched ? "命中" : "未命中";
const basis = { current: "当前名册", frozen: "固定名册", historical: "历史名册" };

function Meter({ value }: { value: number | null }) {
  if (value == null) return <>—</>;
  return <div className="program-ratio">
    <span aria-hidden="true"><i style={{ width: value + "%" }} /></span>{percent(value)}
  </div>;
}

function Rank({ position, returns }: { position?: Position | null; returns: boolean }) {
  if (!position) return <td>—</td>;
  return <td>
    {position.rank ?? "—"} / {position.count}
    <small>较中位 {returns ? points(position.median_delta) : number(position.median_delta, 4)}</small>
    <Meter value={position.percentile} />
  </td>;
}

function Compare({ rows, selected, period, choose, reference, fields }: {
  rows: Row[]; selected?: Row; period: number; choose: (symbol: string) => void;
  reference: Row | null; fields: string[];
}) {
  const [field, setField] = useState("");
  const name = fields.includes(field) ? field : "";
  return <>
    {fields.length > 0 && <label className="profile-select">对比数值
      <select value={name} onChange={(e) => setField(e.target.value)}>
        <option value="">近 {period} 日涨跌幅</option>
        {fields.map((key) => <option key={key} value={key}>{label(key)}</option>)}
      </select>
    </label>}
    <div className="table-scroll">
      <table aria-label="逐股对比">
        <thead><tr>
          <th>股票 · 条件</th><th>{name ? label(name) : "近 " + period + " 日"}</th>
          <th>范围排名 / 有效数</th><th>行业排名 / 有效数</th>
          {reference && <th>较参照 {reference.symbol}</th>}
          {!name && <><th>紧邻前段</th><th>两段涨跌幅差</th></>}
          <th>行业</th><th>收盘价</th>
        </tr></thead>
        <tbody>
          {rows.map((row) => {
            const w = row.windows.find((item) => item.window === period);
            const column = row.columns[name];
            const active = row === selected;
            return <tr key={row.symbol} className={active ? "selected" : ""}
              onClick={() => row.in_scope && choose(row.symbol)}>
              <td>
                {row.in_scope ?
                  <button type="button" aria-pressed={active}>
                    <strong>{row.name || row.symbol}</strong>
                    <small>{row.symbol} · {state(row)}</small>
                  </button> : <>{row.symbol}<small>范围外</small></>}
                {row.symbol === reference?.symbol && <small>参照股</small>}
              </td>
              <td>{name ? number(column?.value, 4) : percent(w?.return_pct, 2)}</td>
              <Rank position={name ? column?.scope : w?.scope} returns={!name} />
              <Rank position={name ? column?.industry : w?.industry} returns={!name} />
              {reference && <td>{name ? number(column?.reference_delta, 4) : points(w?.reference_pp)}</td>}
              {!name && <><td>{percent(w?.previous_return_pct, 2)}</td><td>{points(w?.change_pp)}</td></>}
              <td>{row.industry || "—"}</td><td>{number(row.close)}</td>
            </tr>;
          })}
        </tbody>
      </table>
    </div>
    <p>点股票查看下方证据。排名从大到小，并列取最小名次。条形表示升序百分位，越靠右数值越大。组内不足两只有效时不比较中位数和百分位。</p>
  </>;
}

function PathEvidence({ path, days }: { path: NonNullable<Period["path"]>; days: number }) {
  return <div className="profile-evidence">
    <section>
      <h4>动能来源</h4>
      <dl>
        <div><dt>隔夜累计</dt><dd>{percent(path.overnight_pct, 2)}</dd></div>
        <div><dt>日内累计</dt><dd>{percent(path.intraday_pct, 2)}</dd></div>
        <div><dt>单日最大涨跌幅<small>{path.best_date}</small></dt><dd>{percent(path.best_day_pct, 2)}</dd></div>
        <div><dt>剔除该日后</dt><dd>{percent(path.without_best_pct, 2)}</dd></div>
      </dl>
      <p>隔夜从前收算到今开，日内从开盘算到收盘，两者按复利合并。单日取有符号涨跌幅最大的那天。</p>
    </section>
    <section>
      <h4>回撤与修复</h4>
      <dl>
        <div><dt>最大收盘回撤</dt><dd>{percent(path.max_drawdown_pct, 2)}</dd></div>
        {path.trough_date && <>
          <div><dt>对应前高</dt><dd>{path.peak_date}</dd></div>
          <div><dt>回撤低点</dt><dd>{path.trough_date}</dd></div>
          <div><dt>收复该前高</dt><dd>
            {path.recovery_date ? <>{path.recovery_date}<small> · 历时 {path.recovery_days} 日</small></> : "截至期末未收复"}
          </dd></div>
        </>}
        <div><dt>期末距窗口最高收盘</dt><dd>{percent(path.end_drawdown_pct, 2)}</dd></div>
      </dl>
    </section>
    <section>
      <h4>波动与方向</h4>
      <dl>
        <div><dt>上涨 / 下跌 / 平盘</dt><dd>{path.up_days} / {path.down_days} / {days - path.up_days - path.down_days} 天</dd></div>
        <div><dt>日涨跌幅标准差</dt><dd>{percent(path.volatility_pct, 2)}</dd></div>
        <div><dt>路径效率</dt><dd>{percent(path.efficiency * 100)}</dd></div>
      </dl>
      <p>效率是首尾收盘差的绝对值除以每日收盘变动绝对值之和，持续单向变化时为 100%。</p>
    </section>
    <section>
      <h4>成交量</h4>
      <dl>
        <div><dt>有效天数</dt><dd>{path.volume_days} / {days}</dd></div>
        <div><dt>当日 / 此前 {days} 日均量</dt><dd>{number(path.volume_ratio)}</dd></div>
        <div><dt>上涨日 / 下跌日均量</dt><dd>{number(path.up_down_volume_ratio)}</dd></div>
        <div><dt>当日量百分位</dt><dd><Meter value={path.volume_percentile} /></dd></div>
      </dl>
    </section>
  </div>;
}

function Swings({ value }: { value: NonNullable<Period["swings"]> }) {
  const legs = value.current ? [...value.completed, value.current] : value.completed;
  const structure = value.structure == null ? "已确认高低点不足"
    : value.structure === 1 ? "高低点均抬高" : value.structure === -1 ? "高低点均降低" : "高低点未同步变化";
  return <section>
    <h4>收盘波段 · 反向幅度 {percent(value.reversal_pct, 2)}</h4>
    <p>{structure}。相邻两个已确认的转折构成一段。{value.current
      ? <>未完成段{value.direction > 0 ? "上行" : "下行"}，{value.start_confirmed ? "起点已确认" : "起点未确认"}，最近极值在 {value.current_extreme_date}，涨跌计算到截止日。</>
      : "窗口内尚未形成方向。"}</p>
    {legs.length > 0 && <div className="table-scroll">
      <table aria-label="收盘波段">
        <thead><tr><th>波段</th><th>涨跌</th><th>起点</th><th>终点</th><th>交易日数</th><th>终点确认日</th></tr></thead>
        <tbody>{legs.map((leg, i) =>
          <tr key={leg.start_date}>
            <td>{leg.confirmed_at ? "第 " + (i + 1) + " 段" : "未完成"}</td>
            <td>{percent(leg.return_pct, 2)}</td><td>{leg.start_date}</td><td>{leg.end_date}</td>
            <td>{leg.days}</td><td>{leg.confirmed_at ?? "—"}</td>
          </tr>
        )}</tbody>
      </table>
    </div>}
  </section>;
}

function Evidence({ row, active, choose, date }: {
  row: Row; active: Period; choose: (period: number) => void; date: string;
}) {
  return <section className="profile-proof program-proof" aria-label="个股走势证据">
    <header>
      <h3>{row.name} {row.symbol} · 近 {active.window} 日</h3>
      <Link to={`/stock/${row.symbol}?date=${date}`}>查看截止日日线</Link>
    </header>
    <p>本段 {active.start_date ?? "起点不足"} 至 {date}，紧邻前段从 {active.previous_start_date ?? "缺少历史"} 起算。百分位变化仅用两段期末均在同组、两段收盘都完整的成员计算。</p>
    <div className="table-scroll">
      <table aria-label="多窗口涨跌与百分位变化">
        <thead><tr><th>窗口</th><th>前段 → 本段</th><th>涨跌幅差</th><th>范围百分位变化</th><th>行业百分位变化</th></tr></thead>
        <tbody>{row.windows.map((w) =>
          <tr key={w.window} className={w === active ? "selected" : ""} onClick={() => choose(w.window)}>
            <td><button type="button" aria-pressed={w === active}><strong>近 {w.window} 日</strong></button></td>
            <td>{percent(w.previous_return_pct, 2)} → {percent(w.return_pct, 2)}</td>
            <td>{points(w.change_pp)}</td>
            <td>{points(w.scope.percentile_change_pp)}<small>可比 {w.scope.paired} 只</small></td>
            <td>{points(w.industry?.percentile_change_pp)}{w.industry && <small>可比 {w.industry.paired} 只</small>}</td>
          </tr>
        )}</tbody>
      </table>
    </div>
    {active.return_pct == null && <p>
      未计算本段涨跌及路径。{active.missing_date ? "首个收盘缺口在 " + active.missing_date : "交易日历不足。"}
    </p>}
    {active.path && <PathEvidence path={active.path} days={active.window} />}
    {active.swings && <Swings value={active.swings} />}
  </section>;
}

function GroupStats({ group, period, selected }: { group: Group; period: number; selected: boolean }) {
  const item = group.windows.find((w) => w.window === period);
  if (!item) return null;
  return <tr className={selected ? "selected" : ""}>
    <td>{group.industry ?? "原范围"}<small>{group.total} 只</small></td>
    <td><Meter value={item.positive_pct} /><small>{item.positive} / {item.available} 只</small></td>
    <td>{percent(item.median_return_pct, 2)}{group.industry && <small>较范围 {points(item.relative_pp)}</small>}</td>
    <td>{percent(item.max_gain_share_pct)}</td>
    <td>{item.paired} 只</td>
    <td className="profile-pair"><Meter value={item.previous_positive_pct} /><Meter value={item.current_positive_pct} /></td>
    <td>{points(item.breadth_delta_pp)}<small>转正 {item.became_positive} · 转非正 {item.ceased_positive}</small></td>
    <td>{group.matched} / {group.evaluated} 只</td>
  </tr>;
}

function Breadth({ report, period, industry }: { report: Report; period: number; industry?: string | null }) {
  const { industries, scope } = report;
  const same = industries.find((group) => group.industry === industry);
  const groups = same ? [scope, same, ...industries.filter((group) => group !== same)] : [scope, ...industries];
  const title = industries.length ? "行业扩散与集中度" : "范围扩散与集中度";
  return <section>
    <h3>{title} · 近 {period} 日</h3>
    <p>本段上涨占比按完整窗口统计。可比成员要求前后两段都完整、两段期末都在同组。最大单股占比为最大正涨幅除以全部正涨幅之和。</p>
    <div className="table-scroll">
      <table aria-label={title}>
        <thead><tr>
          <th>范围</th><th>上涨 / 完整</th><th>涨跌中位数</th><th>最大单股占比</th>
          <th>可比成员</th><th>可比上涨占比<br />前段 ↓ 本段</th><th>占比变化</th><th>条件命中 / 可判断</th>
        </tr></thead>
        <tbody>{groups.map((group) =>
          <GroupStats group={group} period={period} selected={group === same} key={group.industry} />
        )}</tbody>
      </table>
    </div>
    {report.unclassified > 0 && <p>{report.unclassified} 只缺少行业归属，仅纳入原范围。</p>}
  </section>;
}

export function ProfileResults({ report, program }: { report: Report; program: ResearchProgram }) {
  const [window, setWindow] = useState<number>();
  const [symbol, setSymbol] = useState<string>();
  const { rows, reference, scope, offset, selected } = report;
  const shown = reference && !rows.some((row) => row.symbol === reference.symbol) ? [...rows, reference] : rows;
  const row = shown.find((item) => item.in_scope && item.symbol === symbol) ?? shown.find((item) => item.in_scope);
  const period = scope.windows.find((item) => item.window === window)?.window ?? scope.windows[0]?.window;
  const active = row?.windows.find((item) => item.window === period);
  if (!period) return <p>没有可对比的窗口。</p>;
  return <section className="program-report program-profiles" aria-label="走势与同行">
    <section>
      <div className="profile-heading">
        <h3>{report.as_of} · {basis[report.basis]}</h3>
        <label className="profile-select">走势窗口
          <select value={period} onChange={(e) => setWindow(Number(e.target.value))}>
            {scope.windows.map(({ window: n }) => <option key={n} value={n}>近 {n} 日</option>)}
          </select>
        </label>
      </div>
      <p>原范围 {report.total} 只，条件可判断 {scope.evaluated} 只，命中 {report.matched} 只。
        {rows.length > 0 && <>共选取 {selected} 只，本页第 {offset + 1} 至 {offset + rows.length} 只。</>}
        {offset + rows.length < selected && <>将起始偏移设为 {offset + rows.length} 后重新运行，可查看下一页。</>}
      </p>
      {!rows.length && <p>{selected ? "当前偏移已超出展示名单，请调小起始偏移。" : "截止日无命中，可指定展示代码核对未命中者。"}</p>}
      {reference && !reference.in_scope && <p>参照股 {reference.symbol} 在截止日范围外，无法计算参照差。</p>}
      {shown.length > 0 && <Compare rows={shown} selected={row} period={period} choose={setSymbol}
        reference={reference} fields={program.analysis?.profiles?.columns ?? []} />}
    </section>
    {row && active && <Evidence row={row} active={active} choose={setWindow} date={report.as_of} />}
    <Breadth report={report} period={period} industry={row?.industry} />
  </section>;
}
