import { Check } from "lucide-react";
import { useState } from "react";
import { pathWindows, researchFields, type ProgramDraft } from "../lib/program";
import { AuditEditor } from "./ProgramAudit";
import { ProfileEditor } from "./ProgramProfiles";
import { FactorEditor } from "./ProgramFactors";
import { SimilarEditor } from "./ProgramSimilar";
import { SegmentEditor } from "./ProgramSegments";

export const researchTabs = [
  ["audit", "条件贡献", "哪些条件改变了样本？"],
  ["profiles", "走势与同行", "变化来自哪些交易日？"],
  ["factors", "因子验证", "跨日期的关系稳定吗？"],
  ["similar", "相似案例", "哪些走势可以对照？"],
  ["segments", "风格与题材", "组内上涨面在扩大吗？"],
] as const;

export function ProgramResearch({ draft, update }: {
  draft: ProgramDraft; update: (patch: Partial<ProgramDraft>) => void;
}) {
  const [selected, select] = useState<typeof researchTabs[number][0]>();
  const active = selected ?? researchTabs.find(([key]) => draft[key])?.[0];
  const { rules, fields, capFields } = researchFields(draft);
  const windows = pathWindows(draft.windows);
  return (
    <section className="program-research" aria-label="专项分析设置">
      <div className="formula-heading">
        <h2>专项分析</h2>
        <span>可多选 · 共用事件定义与研究范围</span>
      </div>
      <div className="research-choices">
        {researchTabs.map(([key, label, hint]) => (
          <button key={key} type="button" aria-pressed={active === key} onClick={() => select(key)}>
            <strong>{label}{draft[key] && <Check size={15} aria-label="已启用" />}</strong>
            <small>{hint}</small>
          </button>
        ))}
      </div>
      {active && <div className="research-options">
        {active === "audit" && <AuditEditor value={draft.audit} rules={rules} windows={windows} onChange={audit => update({ audit })} />}
        {active === "profiles" && <ProfileEditor value={draft.profiles} fields={fields} onChange={profiles => update({ profiles })} />}
        {active === "factors" && <FactorEditor value={draft.factors} fields={fields} capFields={capFields} windows={windows} onChange={factors => update({ factors })} />}
        {active === "similar" && <SimilarEditor value={draft.similar} fields={fields} onChange={similar => update({ similar })} />}
        {active === "segments" && <SegmentEditor value={draft.segments} rules={rules} onChange={segments => update({ segments })} />}
      </div>}
      {(active || draft.only || draft.timeline || draft.explain.trim()) && <>
        <div className="program-choices">
          <label><input type="checkbox" checked={draft.only} onChange={e => update({ only: e.target.checked })} />
            仅做专项分析
          </label>
        </div>
        {draft.only && <p>仍显示截止日名单和覆盖。跳过主事件的历史明细和路径汇总，专项中的后续窗口继续计算。</p>}
      </>}
    </section>
  );
}
