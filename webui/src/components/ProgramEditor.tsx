import { ChevronDown, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { metricTitle, readableFormula, type ProgramDraft } from "../lib/program";
import { FIELDS, MAX_METRICS, SAMPLE_LABELS, SWING_FIELDS } from "../lib/study";
import { SwingSettings } from "./SwingSettings";
import { MetricWindows } from "./MetricWindows";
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
          对比原范围用 scope_excess 或 scope_percentile，对比行业用 industry_excess 或
          industry_percentile。使用 index_return 时填写基准指数代码。
        </p>
      </details>
    </section>
  );
}

export function ProgramEditor({ draft, update }: Props) {
  const [editing, setEditing] = useState(false);
  return (
    <>
      <TrendScopeEditor
        draft={draft.scope}
        compareDates={false}
        onChange={(scope) => update({ scope })}
      />
      <div className="program-settings">
        <label>
          历史范围（交易日）
          <input
            type="number"
            min={1}
            max={252}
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
          基准指数（可选）
          <input
            value={draft.benchmark}
            placeholder="如 000300.SH"
            onChange={(e) => update({ benchmark: e.target.value })}
          />
        </label>
      </div>
      <details className="program-options">
        <summary>
          路径阈值与明细条数 <ChevronDown size={14} />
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
        </div>
      </details>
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
            {draft.metrics.map((metric, index) => (
              <div key={index}>
                <code>{metric.name}</code>
                <span>{metricTitle(metric)}</span>
              </div>
            ))}
          </section>
          <section>
            <h3>判断过程</h3>
            {draft.rules.map(({ name, expression }, index) => (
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
    </>
  );
}
