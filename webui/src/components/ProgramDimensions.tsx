import { Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { ResearchProgram } from "../api/client";
import "../styles/programDimensions.css";

export type Dimensions = Pick<ResearchProgram, "market" | "inputs" | "historical_scope" | "sweep" | "execution">;
type Market = NonNullable<Dimensions["market"]>[string];
type Input = NonNullable<Dimensions["inputs"]>[string];
type Costs = NonNullable<Dimensions["execution"]>;

const breadth = {
  advance_pct: "全市场上涨占比（%）", decline_pct: "全市场下跌占比（%）",
  median_pct: "全市场涨跌中位数（%）", amount_yi: "全市场成交额（亿元）", valid_count: "有效股票数",
};
const indices = {
  return_pct: "区间涨跌幅（%）", ma_gap_pct: "均线偏离（%）",
  drawdown_pct: "回撤（%）", volatility_pct: "波动率（%）",
};
const bars = { open: "开盘价", high: "最高价", low: "最低价", close: "收盘价", volume: "成交量", return_pct: "涨跌幅（%）" };
const columns = {
  finance: { roe: "净资产收益率（%）", netprofit_yoy: "净利润同比（%）", or_yoy: "营业收入同比（%）" },
  valuation: {
    pe_ttm: "市盈率 TTM", pb: "市净率", ps_ttm: "市销率 TTM", dv_ttm: "股息率 TTM（%）",
    total_mv: "总市值（万元）", circ_mv: "流通市值（万元）", volume_ratio: "量比",
  },
  chip: {
    cost_5pct: "5 分位成本", cost_15pct: "15 分位成本", cost_50pct: "中位成本",
    cost_85pct: "85 分位成本", cost_95pct: "95 分位成本", weight_avg: "加权平均成本", winner_rate: "获利筹码占比",
  },
  moneyflow: {
    net_amount: "净流入额（万元）", buy_elg_amount: "特大单净流入额（万元）", buy_lg_amount: "大单净流入额（万元）",
    buy_md_amount: "中单净流入额（万元）", buy_sm_amount: "小单净流入额（万元）",
  },
  period: { ...bars, ma_close: "收盘均线" },
  minute: { ...bars, amount: "成交额（元）", amplitude_pct: "振幅（%）", vwap: "量加权均价" },
};
export const marketNames: Record<string, string> = { ...breadth, ...indices };
export function inputName(item: Input): string {
  if (item.kind === "series") return item.unit ? `${item.source}（${item.unit}）` : item.source;
  const fields: Record<string, string> = columns[item.kind];
  if (item.kind === "chip") {
    const rate = item.field === "winner_rate";
    return fields[item.field] + (item.change ? (rate ? "变化（百分点）" : "变化（%）") : rate ? "（%）" : "（元）");
  }
  return fields[item.field] ?? item.field;
}
const groups: [string, Input][] = [
  ["财务", { kind: "finance", field: "roe" }],
  ["估值", { kind: "valuation", field: "pe_ttm" }],
  ["筹码", { kind: "chip", field: "cost_50pct", change: false, verify_distribution: false }],
  ["资金", { kind: "moneyflow", field: "net_amount" }],
  ["周月线", { kind: "period", period: "week", field: "close", window: 1 }],
  ["分钟", { kind: "minute", field: "return_pct", start: "", end: "", freq: 5 }],
];
const charges: Record<Exclude<keyof Costs, "exit_at">, string> = {
  shares: "初始股数", max_participation_pct: "成交占比上限（%）", min_commission: "每笔最低佣金（元）",
  commission_bps: "单边佣金（基点）", transfer_bps: "单边过户费（基点）",
  stamp_tax_bps: "期末印花税（基点）", slippage_bps: "单边滑点（基点）",
};
const costKeys = Object.keys(charges) as (keyof typeof charges)[];
const isIndex = (field: string) => Object.hasOwn(indices, field);
const options = (items: Record<string, string>) =>
  Object.entries(items).map(([value, title]) => <option key={value} value={value}>{title}</option>);

export function dimensionsError(value: Dimensions) {
  const axes = Object.entries(value.sweep?.axes ?? {});
  for (const record of [value.market, value.inputs, value.sweep?.axes]) {
    if (Object.keys(record ?? {}).some((name) => !name.trim())) return "请填写研究变量与参数的名称。";
  }
  for (const [name, item] of Object.entries(value.market ?? {})) {
    if (isIndex(item.field) && !item.benchmark?.trim()) return `请为「${name}」填写指数或 ETF 代码。`;
    if (!Number.isInteger(item.window) || item.window < 1) return `请填写「${name}」的交易日数。`;
  }
  for (const [name, item] of Object.entries(value.inputs ?? {})) {
    if (item.kind === "period" && (!Number.isInteger(item.window) || item.window < 1))
      return `请填写「${name}」的周期数。`;
    if (item.kind === "minute" && (!item.start || !item.end || item.start >= item.end))
      return `请核对「${name}」的分钟区间。`;
  }
  for (const [name, args] of axes) {
    if (!args.length || !args.every(Number.isFinite)) return `请为「${name}」填写逗号分隔的数值。`;
    if (new Set(args).size !== args.length) return `参数「${name}」有重复取值。`;
  }
  if (axes.reduce((n, [, args]) => n * args.length, 1) > 64) return "最多可同时比较 64 组参数。";
  const costs = value.execution;
  if (costs && costKeys.some((key) => !Number.isFinite(costs[key]) || costs[key] < 0))
    return "请填完整成交假设，费用为零时填 0。";
  if (costs && (!Number.isInteger(costs.shares) || costs.shares <= 0 || costs.max_participation_pct <= 0 || costs.max_participation_pct > 100))
    return "股数应为正整数，成交占比上限应大于 0 且不超过 100%。";
}

function NamedRows<T>({ items, label, edit, children }: {
  items: Record<string, T>; label: string;
  edit: (items: Record<string, T>) => void;
  children: (value: T, change: (v: T) => void, title: string) => ReactNode;
}) {
  const [warning, warn] = useState("");
  const rows = Object.entries(items);
  return <>
    {rows.map(([name, item], index) => {
      const title = `${label} ${index + 1}`;
      return <div key={index} className="dimension-line">
        <input value={name} aria-label={title + " 名称"} placeholder="公式名称" onChange={({ target }) => {
          const alias = target.value;
          if (alias !== name && Object.hasOwn(items, alias)) return warn("此名称已被使用。");
          warn("");
          edit(Object.fromEntries(rows.map(([key, value]) => [key === name ? alias : key, value])));
        }} />
        {children(item, (next) => edit({ ...items, [name]: next }), title)}
        <button type="button" className="icon-button" aria-label={"移除" + title}
          onClick={() => { warn(""); edit(Object.fromEntries(rows.filter(([key]) => key !== name))); }}>
          <Trash2 size={16} />
        </button>
      </div>;
    })}
    {warning && <p role="alert">{warning}</p>}
  </>;
}

function FieldInput({ item, change, title }: { item: Input; change: (v: Input) => void; title: string }) {
  if (item.kind === "series") return <span>
    {inputName(item)} · 自带 {item.rows.length} 条 · 按可见日对齐，在程序 JSON 中编辑
  </span>;
  const rows = "rows" in item && item.rows;
  return <>
    <select aria-label={title + " 字段"} value={item.field} disabled={Boolean(rows && item.kind === "finance")}
      onChange={({ target }) => change({ ...item, field: target.value } as Input)}>
      {options(columns[item.kind])}
    </select>
    {item.kind === "chip" && <>
      <label><input type="checkbox" checked={item.change ?? false}
        onChange={e => change({ ...item, change: e.target.checked })} />相邻日变化</label>
      <label><input type="checkbox" checked={item.verify_distribution ?? false}
        onChange={e => change({ ...item, verify_distribution: e.target.checked })} />核对明细权重（指定代码池）</label>
      <small>{inputName(item)} · 盘后估计，下一交易日可见，成本换算至可见日基准</small>
    </>}
    {item.kind === "period" && <>
      <select aria-label={title + " 周期"} value={item.period}
        onChange={({ target }) => change({ ...item, period: target.value === "week" ? "week" : "month" })}>
        <option value="week">已完成周线</option><option value="month">已完成月线</option>
      </select>
      <input aria-label={title + " 周期数"} type="number" min={1} max={item.period === "week" ? 52 : 36}
        placeholder="周期数" value={item.window || ""} onChange={({ target }) => change({ ...item, window: target.valueAsNumber })} />
    </>}
    {item.kind === "minute" && <>
      <select aria-label={title + " 频率"} value={item.freq} disabled={Boolean(rows)}
        onChange={({ target }) => {
          const freq = Number(target.value) as typeof item.freq;
          change({ ...item, freq, provider: freq === 1 && item.provider === "baostock" ? null : item.provider });
        }}>
        {[1, 5, 15, 30, 60].map(n => <option key={n} value={n}>{n} 分钟</option>)}
      </select>
      {!rows && <select aria-label={title + " 数据源"} value={item.provider ?? ""}
        onChange={({ target }) => change({ ...item, provider: (target.value || null) as typeof item.provider })}>
        <option value="">默认 · {item.freq === 1 ? "TuShare" : "BaoStock"}</option>
        <option value="tushare">TuShare</option>
        {item.freq > 1 && <option value="baostock">BaoStock</option>}
      </select>}
      <input aria-label={title + " 开始"} type="time" value={item.start} onChange={({ target }) => change({ ...item, start: target.value })} />
      <input aria-label={title + " 结束"} type="time" value={item.end} onChange={({ target }) => change({ ...item, end: target.value })} />
    </>}
    {rows && <small>程序附带 {rows.length} 条记录</small>}
  </>;
}

function AxisInput({ args, edit, title }: { args: number[]; edit: (values: number[]) => void; title: string }) {
  // 保留输入中的小数点、分隔符与负号。重新载入程序时使用外部传入的数值。
  const [draft, set] = useState<{ raw: string; parsed: number[] }>();
  return <input className="dimension-axis" aria-label={title + " 取值"} placeholder="用逗号分隔多个数值"
    value={draft?.parsed === args ? draft.raw : args.join(", ")}
    onChange={({ target: { value: raw } }) => {
      const parsed = raw.split(/[,，、\s]+/).filter(Boolean).map(Number);
      set({ raw, parsed });
      edit(parsed);
    }} />;
}

export function ProgramDimensions({ value, onChange, locked }: {
  value: Dimensions; onChange: (v: Dimensions) => void; locked: boolean;
}) {
  const { historical_scope: history, inputs = {}, market = {}, execution, sweep } = value;
  const axes = sweep?.axes ?? {};
  const patch = (part: Partial<Dimensions>) => onChange({ ...value, ...part });
  const name = (prefix: string) => {
    let i = 1;
    while ([market, inputs, axes].some(row => Object.hasOwn(row, prefix + i))) i++;
    return prefix + i;
  };
  const variableCount = Object.keys(market).length + Object.keys(inputs).length;
  const count = Object.values(axes).reduce((n, axis) => n * axis.length, 1);
  const summary = [history && "历史范围", variableCount && `${variableCount} 个变量`, sweep && `${count} 组参数`, execution && "成交模拟"].filter(Boolean);
  return <details className="program-dimensions">
    <summary>市场、财务与研究实验{summary.length > 0 && <small> · {summary.join(" · ")}</small>}</summary>
    <section>
      <label className="dimension-toggle">
        <input type="checkbox" checked={!!history} disabled={locked || !!history?.periods}
          onChange={({ target }) => patch({ historical_scope: target.checked ? {} : null })} />
        按历史时点还原成员与行业
      </label>
      <p>{locked ? "解除固定后可切换历史范围。" : history?.periods
        ? `已导入 ${history.periods.length} 段成员记录，沿用文件中的生效日期。`
        : "按各交易日核对上市、退市、简称和行业。请选择全市场或明确的代码池。"}</p>
    </section>
    <section>
      <h3>公式变量</h3>
      <p>在事件条件或计算步骤中直接使用左侧名称。财务指标按公告日之后可见的值计算，周月线只取已结束的周期。</p>
      <NamedRows items={market} label="市场变量" edit={market => patch({ market })}>
        {(item, change, title) => <>
          <select aria-label={title + " 字段"} value={item.field} onChange={({ target }) => {
            const field = target.value as Market["field"];
            change(isIndex(field) ? { field, window: item.window, benchmark: item.benchmark ?? "" } : { field, window: 1 });
          }}>
            <optgroup label="市场分布">{options(breadth)}</optgroup>
            <optgroup label="指数或 ETF">{options(indices)}</optgroup>
          </select>
          {isIndex(item.field) && <>
            <input aria-label={title + " 基准"} value={item.benchmark ?? ""} placeholder="指数或 ETF 代码"
              onChange={({ target }) => change({ ...item, benchmark: target.value })} />
            <input aria-label={title + " 日数"} type="number" min={1} max={360} value={item.window || ""} placeholder="交易日数"
              onChange={({ target }) => change({ ...item, window: target.valueAsNumber })} />
          </>}
        </>}
      </NamedRows>
      <NamedRows items={inputs} label="研究变量" edit={inputs => patch({ inputs })}>
        {(item, change, title) => <FieldInput item={item} change={change} title={title} />}
      </NamedRows>
      <div className="dimension-actions">
        <button className="small-link" type="button" disabled={Object.keys(market).length >= 12}
          onClick={() => patch({ market: { ...market, [name("市场")]: { field: "advance_pct", window: 1 } } })}>
          <Plus size={15} />市场环境
        </button>
        {groups.map(([label, item]) => <button key={item.kind} type="button" className="small-link"
          disabled={Object.keys(inputs).length >= 24}
          onClick={() => patch({ inputs: { ...inputs, [name(label)]: item } })}>
          <Plus size={15} />{label}
        </button>)}
      </div>
      {Object.values(inputs).some(item => item.kind === "minute") &&
        <p>分钟区间使用北京时间，按所选频率对齐。交易时段为 09:30–11:30、13:00–15:00。</p>}
    </section>
    <section>
      <div className="dimension-actions">
        <h3>参数实验</h3>
        <button type="button" className="small-link" disabled={Object.keys(axes).length >= 6}
          onClick={() => patch({ sweep: { ...sweep, axes: { ...axes, [name("参数")]: [] } } })}>
          <Plus size={15}/>添加参数
        </button>
      </div>
      {sweep && <>
        <p>在公式中引用参数名。各项依次组合，第一组作为对照。共 {count} 组，最多 64 组。</p>
        <NamedRows items={axes} label="参数" edit={next => patch({ sweep: Object.keys(next).length ? { ...sweep, axes: next } : null })}>
          {(args, edit, title) => <AxisInput args={args} edit={edit} title={title} />}
        </NamedRows>
        <label className="dimension-date">验证起点（选填）
          <input type="date" aria-label="验证起点（选填）" value={sweep.validation_start ?? ""}
            onChange={({ target }) => patch({ sweep: { ...sweep, validation_start: target.value || null } })} />
          <small>从这一天开始单独验证，跨界的价格路径不计入前后两段。</small>
        </label>
      </>}
    </section>
    <section>
      <label className="dimension-toggle">
        <input type="checkbox" checked={!!execution}
          onChange={({ target }) => patch({ execution: target.checked
            ? { ...Object.fromEntries(costKeys.map(key => [key, NaN])), exit_at: "close" } as Costs : null })} />
        模拟成交约束与成本
      </label>
      {execution && <>
        <label>退出时点
          <select value={execution.exit_at ?? "close"} onChange={e =>
            patch({ execution: { ...execution, exit_at: e.target.value === "next_open" ? "next_open" : "close" } })}>
            <option value="close">第 N 场收盘</option>
            <option value="next_open">持满 N 场后次日开盘</option>
          </select>
        </label>
        <p>信号日收盘后，下一交易日开盘进入。核对停牌、涨跌停与成交量约束。同日往返受 T+1 限制。1 基点等于 0.01%。</p>
        <div className="dimension-costs">
          {costKeys.map(key => <label key={key}>{charges[key]}
            <input type="number" min={0} step={key === "shares" ? 1 : "any"}
              value={Number.isFinite(execution[key]) ? execution[key] : ""}
              onChange={({ target }) => patch({ execution: { ...execution, [key]: target.valueAsNumber } })} />
          </label>)}
        </div>
      </>}
    </section>
  </details>;
}
