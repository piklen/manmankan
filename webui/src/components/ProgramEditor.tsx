import { ChevronDown, LockKeyhole, LockKeyholeOpen, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import {
  barNames,
  groupingLabels,
  hasStandardAnalysis,
  metricTitle,
  readableFormula,
  type ProgramDraft,
} from "../lib/program";
import { FIELDS, MAX_METRICS, SAMPLE_LABELS, SWING_FIELDS } from "../lib/study";
import { SwingSettings } from "./SwingSettings";
import { MetricWindows } from "./MetricWindows";
import { ProgramDimensions } from "./ProgramDimensions";
import { ProgramResearch } from "./ProgramResearch";
import { TrendScopeEditor } from "./TrendScopeEditor";

type Props = { draft: ProgramDraft; update: (patch: Partial<ProgramDraft>) => void };

function FormulaEditor({ draft, update }: Props) {
  const { metrics, rules } = draft;
  return (
    <section className="formula-editor">
      <h3>
        指标 <small>在公式中使用左侧名称</small>
      </h3>
      {metrics.map((metric, index) => {
        const label = `指标 ${index + 1}`;
        const edit = (patch: Partial<typeof metric>) =>
          update({ metrics: metrics.map((item, i) => (i === index ? { ...item, ...patch } : item)) });
        return (
          <div key={index}>
            <input
              aria-label={`${label} 名称`}
              value={metric.name}
              onChange={(e) => edit({ name: e.target.value })}
            />
            <select
              aria-label={`${label} 字段`}
              value={metric.field}
              onChange={(e) =>
                edit({
                  field: e.target.value as typeof metric.field,
                  window: "",
                  secondary: "",
                })
              }
            >
              {Object.entries(FIELDS).map(
                ([key, info]) =>
                  key !== "shape_distance" && (
                    <option key={key} value={key}>
                      {info.label}
                    </option>
                  ),
              )}
            </select>
            <MetricWindows
              field={metric.field}
              draft={metric}
              mode="screen"
              label={label}
              onChange={edit}
            />
            <button
              type="button"
              className="icon-button"
              aria-label={`移除${label}`}
              onClick={() => update({ metrics: metrics.filter((_, i) => i !== index) })}
            >
              <Trash2 size={16} />
            </button>
          </div>
        );
      })}
      <button
        type="button"
        className="small-link"
        disabled={metrics.length >= MAX_METRICS}
        onClick={() =>
          update({
            metrics: [...metrics, { name: "", field: "change_pct", window: "" }],
          })
        }
      >
        <Plus size={15} />
        添加指标
      </button>
      {metrics.some(({ field }) => SWING_FIELDS.has(field)) && (
        <SwingSettings
          value={draft.scope.swingReversal}
          onChange={(swingReversal) => update({ scope: { ...draft.scope, swingReversal } })}
        />
      )}
      <h3>
        计算步骤 <small>可引用指标与其他步骤</small>
      </h3>
      {rules.map(({ name, expression }, index) => {
        const edit = (patch: Partial<ProgramDraft["rules"][number]>) =>
          update({ rules: rules.map((item, i) => (i === index ? { ...item, ...patch } : item)) });
        return (
          <div key={index}>
            <input
              aria-label={`步骤 ${index + 1} 名称`}
              value={name}
              onChange={(e) => edit({ name: e.target.value })}
            />
            <input
              className="program-expression"
              spellCheck={false}
              aria-label={`步骤 ${index + 1} 公式`}
              value={expression}
              onChange={(e) => edit({ expression: e.target.value })}
            />
            <button
              type="button"
              className="icon-button"
              aria-label={`移除步骤 ${index + 1}`}
              onClick={() => update({ rules: rules.filter((_, i) => i !== index) })}
            >
              <Trash2 size={16} />
            </button>
          </div>
        );
      })}
      <button
        type="button"
        className="small-link"
        disabled={rules.length >= MAX_METRICS}
        onClick={() =>
          update({
            rules: [...rules, { name: "", expression: "" }],
          })
        }
      >
        <Plus size={15} />
        添加步骤
      </button>
      <details className="program-help">
        <summary>公式用法</summary>
        <p>
          用 <code>and</code>、<code>or</code>、<code>not</code> 组合条件。例如给当日涨跌幅命名为{" "}
          <code>r</code>，写 <code>count(r &gt; 0, 5) == 3</code> 可核对最近 5 个交易日是否恰有 3 日收涨。
        </p>
        <p>
          日线直接使用 open、high、low、close 和 volume。历史窗口可用
          lag、count、every、any_of、since、then、cross_above、cross_below、mean、lowest、highest 和 abs。
        </p>
        <p>
          <code>then(a, b, n)</code> 要求今天满足 b，前 n 个交易日至少一天满足 a。<code>since(a, n)</code>{" "}
          计算最近 n 日内上次满足 a 距今的交易日数，今天满足记为 0，窗口内未出现则未知。
        </p>
        <p>
          <code>where(b, x, y)</code> 在 b 成立时取 x，不成立时取 y。<code>value_when(x, b, n)</code>{" "}
          取最近 n 日内上次 b 成立时的 x。 统计可用 sum_of、median、stdev、corr、percentile。
          <code>atr(n)</code> 计算 n 日平均真实波幅。
        </p>
        <p>
          对比原范围用 scope_excess 或 scope_percentile，对比行业用 industry_excess 或
          industry_percentile。<code>scope_share(b)</code> 计算成立占比，<code>scope_mean(x)</code>{" "}
          计算平均值，
          <code>scope_rank(x, b)</code> 对满足 b 的成员按 x 降序排名。把 scope 换成 industry
          可对照行业。指数用 index_return，ETF 用 etf_return 并在代码前加 ETF:。
        </p>
      </details>
    </section>
  );
}

function AnalysisOptions({ draft, update }: Props) {
  const { compare, grouping } = draft;
  const names = draft.rules.map(({ name }) => name.trim()).filter(Boolean);
  const inputs = new Map(Object.entries(barNames));
  for (const name of Object.keys(draft.dimensions.inputs ?? {})) inputs.set(name, "研究输入");
  for (const name of Object.keys(draft.dimensions.market ?? {})) inputs.set(name, "市场环境");
  for (const metric of draft.metrics) {
    if (metric.name.trim()) inputs.set(metric.name.trim(), metricTitle(metric));
  }
  for (const name of names) inputs.set(name, "计算步骤");
  return (
    <details className="program-options program-analysis">
      <summary>
        对照、分组与逐股核查 {hasStandardAnalysis(draft) && <span>已设置</span>}
        <ChevronDown size={14} />
      </summary>
      <div className="program-choices">
        <label>
          <input
            type="checkbox"
            checked={draft.timeline}
            onChange={(e) => update({ timeline: e.target.checked })}
          />
          逐日变化 · 查看每天的新增、持续和退出名单
        </label>
      </div>
      <p>逐日比较主条件和前一交易日的命中名单。未选作入样日的交易日也会列出。</p>
      <div className="program-settings">
        <label>
          历史事件分组
          <select
            value={grouping}
            onChange={(e) => update({ grouping: e.target.value as ProgramDraft["grouping"] })}
          >
            {Object.entries(groupingLabels).map(([key, title]) => (
              <option key={key} value={key}>
                {title}
              </option>
            ))}
          </select>
        </label>
        {grouping === "buckets" && (
          <>
            <label>
              数值分组字段
              <select
                value={draft.bucketMetric}
                onChange={(e) => update({ bucketMetric: e.target.value })}
              >
                <option value="">请选择数值字段</option>
                {Array.from(inputs, ([name, label]) => (
                  <option key={name} value={name}>
                    {name} · {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="program-wide">
              分界值（从小到大）
              <input
                value={draft.bucketCuts}
                placeholder="最多 20 个，用逗号分隔"
                onChange={(e) => update({ bucketCuts: e.target.value })}
              />
            </label>
          </>
        )}
      </div>
      {grouping === "buckets" && <p>数值等于分界值时计入右侧区间，缺失值单列。</p>}
      <div className="program-settings">
        <label className="program-wide">
          历史入样日期
          <textarea
            rows={2}
            value={draft.sampleDates}
            placeholder="YYYY-MM-DD，多个用逗号分隔，留空包括全部交易日"
            onChange={(e) => update({ sampleDates: e.target.value })}
          />
        </label>
        <label className="program-wide">
          截止日核查代码
          <textarea
            rows={2}
            value={draft.explain}
            placeholder="最多 50 个六位股票代码，用逗号分隔"
            onChange={(e) => update({ explain: e.target.value })}
          />
        </label>
      </div>
      <p>只限定历史事件的入样日期。截止日核查会列出指定股票的分项数值，包括未命中的股票。</p>
      <div className="program-choices">
        <label>
          <input
            type="checkbox"
            checked={draft.commonWindows}
            onChange={(e) => update({ commonWindows: e.target.checked })}
          />
          另算所有观察窗口都完整的共同样本
        </label>
      </div>
      <h3>对照步骤</h3>
      <p>选择能判断成立与否的计算步骤，最多 12 个。每项在相同范围内按相同策略独立采样。</p>
      {names.length + compare.length === 0 && <p>先在「编辑指标与公式」中添加步骤。</p>}
      <div className="program-choices">
        {[...new Set([...names, ...compare])].map((name) => (
          <label key={name}>
            <input
              type="checkbox"
              aria-label={`对照 ${name}`}
              checked={compare.includes(name)}
              disabled={compare.length >= 12 && !compare.includes(name)}
              onChange={(e) =>
                update({
                  compare: e.target.checked
                    ? [...compare, name]
                    : compare.filter((item) => item !== name),
                })
              }
            />
            {name}
            {!names.includes(name) && "（已移除）"}
          </label>
        ))}
      </div>
    </details>
  );
}

export function ProgramEditor({
  draft,
  update,
  onFreeze,
  freezing,
}: Props & { onFreeze?: () => void; freezing: boolean }) {
  const [editing, setEditing] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const compact = !expanded && (draft.metrics.length > 4 || draft.rules.length > 4);
  const frozen = draft.frozenScope;
  return (
    <>
      <div className="program-scope">
        <TrendScopeEditor
          draft={draft.scope}
          compareDates={false}
          fixed={Boolean(frozen)}
          onChange={(scope) => update({ scope })}
        />
        {frozen ? (
          <button type="button" className="small-link" onClick={() => update({ frozenScope: undefined })}>
            <LockKeyholeOpen size={15} />
            解除固定
          </button>
        ) : draft.dimensions.historical_scope ? (
          <span className="small-link">逐日还原</span>
        ) : (
          <button
            type="button"
            className="small-link"
            title="用本机目录保存本次范围内的股票、简称和行业，便于重复对照"
            disabled={!onFreeze || freezing}
            onClick={onFreeze}
          >
            <LockKeyhole size={15} />
            {freezing ? "正在固定" : "固定范围"}
          </button>
        )}
        {frozen && (
          <p role="status">
            <strong>已固定 {Object.keys(frozen.members).length} 只</strong>
            沿用 <time dateTime={frozen.captured_at}>
              {new Date(frozen.captured_at).toLocaleString("zh-CN", { dateStyle: "medium", timeStyle: "short" })}
            </time> 保存的名单、简称和行业，历史当日成分可能不同。每次运行会重新读取行情。下载程序可保留此范围。
          </p>
        )}
      </div>
      <div className="program-settings">
        <label>
          历史范围（交易日）
          <input
            type="number"
            min={1}
            max={1260}
            value={draft.lookback}
            onChange={(e) => update({ lookback: e.target.value })}
          />
        </label>
        <label>
          事件采样
          <select
            value={draft.policy}
            onChange={(e) => update({ policy: e.target.value as ProgramDraft["policy"] })}
          >
            {Object.entries(SAMPLE_LABELS).map(([value, label]) => (
              <option value={value} key={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          事件后观察（交易日）
          <input
            value={draft.windows}
            placeholder="多个天数用逗号分隔"
            onChange={(e) => update({ windows: e.target.value })}
          />
        </label>
        <label>
          基准指数或 ETF（可选）
          <input
            value={draft.benchmark}
            placeholder="000300.SH 或 ETF:510300.SH"
            onChange={(e) => update({ benchmark: e.target.value })}
          />
        </label>
      </div>
      {draft.policy === "first" && draft.event.trim() === "close > 0" && (
        <p className="program-sampling-tip">
          “首次满足”要求前一天明确不符合。有收盘价的股票通常不会触发，若想统计所有有行情的股票日，
          <button type="button" className="small-link" onClick={() => update({ policy: "every" })}>改为每次满足</button>。
        </p>
      )}
      <details className="program-options">
        <summary>
          路径阈值与明细条数 {Number(draft.offset) > 0 && <span>跳过 {draft.offset} 条</span>}
          <ChevronDown size={14} />
        </summary>
        <p>收盘涨跌以事件日收盘为基准，回撤从期间收盘峰值计算。幅度用正数，留空不统计该项。</p>
        <div className="program-settings">
          {(
            [
              ["rise", "上涨幅度"],
              ["fall", "下跌幅度"],
              ["drawdown", "回撤幅度"],
            ] as const
          ).map(([key, label]) => (
            <label key={key}>
              {label}（%）
              <input
                type="number"
                step="any"
                value={draft[key]}
                onChange={(e) => update({ [key]: e.target.value })}
              />
            </label>
          ))}
          <label>
            事件明细上限
            <input
              type="number"
              min={1}
              max={5000}
              value={draft.limit}
              onChange={(e) => update({ limit: e.target.value })}
            />
          </label>
          <label>
            跳过明细条数
            <input
              type="number"
              min={0}
              max={12600000}
              value={draft.offset}
              onChange={(e) => update({ offset: e.target.value })}
            />
          </label>
        </div>
        <p>历史明细按日期从近到远排列。修改后需重新运行，跳过的明细仍计入汇总。</p>
      </details>
      <ProgramDimensions
        value={draft.dimensions}
        locked={Boolean(frozen)}
        onChange={(dimensions) => update({ dimensions })}
      />
      <div className="formula-heading">
        <h2>事件定义</h2>
        <button
          type="button"
          className="small-link"
          aria-expanded={editing}
          onClick={() => setEditing(!editing)}
        >
          {editing ? "查看概况" : "编辑指标与公式"}
        </button>
      </div>
      {editing ? (
        <FormulaEditor draft={draft} update={update} />
      ) : (
        <div className="program-map">
          <section>
            <h3>计算指标</h3>
            {!draft.metrics.length && <p>直接使用日线与公式。</p>}
            {draft.metrics.slice(0, compact ? 4 : undefined).map((metric, index) => (
              <div key={index}>
                <code>{metric.name}</code>
                <span>{metricTitle(metric)}</span>
              </div>
            ))}
          </section>
          <section>
            <h3>判断过程</h3>
            {draft.rules.slice(0, compact ? 4 : undefined).map(({ name, expression }, index) => (
              <div key={index}>
                <code>{name}</code>
                <span>{readableFormula(expression, draft)}</span>
              </div>
            ))}
            {draft.event && (
              <div className="program-event">
                <strong>事件</strong>
                <span>{readableFormula(draft.event, draft)}</span>
              </div>
            )}
            {!draft.event && !draft.rules.length && <p>填写事件条件，或添加指标和计算步骤。</p>}
          </section>
        </div>
      )}
      {!editing && (draft.metrics.length > 4 || draft.rules.length > 4) && (
        <button type="button" className="small-link program-expand" aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>
          {expanded ? "收起明细" : `展开全部 ${draft.metrics.length} 个指标和 ${draft.rules.length} 个步骤`}
        </button>
      )}
      <ProgramResearch draft={draft} update={update} />
      <AnalysisOptions draft={draft} update={update} />
      <details className="program-options">
        <summary><ChevronDown size={15} />研究备注与版本 {draft.note && <span>{draft.note.revision}</span>}</summary>
        <p>随程序和完整结果保存，不参与计算。分享前请检查备注和来源是否适合公开。</p>
        {draft.note ? <>
          <div className="program-settings">
            <label className="program-wide">研究问题
              <input maxLength={500} value={draft.note.question}
                onChange={e => update({ note: { ...draft.note!, question: e.target.value } })} />
            </label>
            <label>实验版本
              <input maxLength={80} value={draft.note.revision}
                onChange={e => update({ note: { ...draft.note!, revision: e.target.value } })} />
            </label>
            <label className="program-wide">什么证据会削弱假设
              <input maxLength={1000} value={draft.note.counterevidence ?? ""}
                onChange={e => update({ note: { ...draft.note!, counterevidence: e.target.value || null } })} />
            </label>
          </div>
          {draft.note.sources?.map((s, i) => <p key={i}>来源 · {s}</p>)}
          <button type="button" className="small-link" onClick={() => update({ note: null })}>移除研究备注</button>
        </> : <button type="button" className="small-link" onClick={() => update({ note: { question: "", revision: "1" } })}>添加研究备注</button>}
      </details>
    </>
  );
}
