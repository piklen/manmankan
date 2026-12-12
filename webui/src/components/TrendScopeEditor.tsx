import { useId, type Ref } from "react";
import { ArrowRight, ChevronDown, SlidersHorizontal } from "lucide-react";
import { Link } from "react-router-dom";
import type { TrendSearchResult } from "../api/client";
import { BOARD_LABELS, industryToken, type Board, type ScreenerDraft } from "../lib/screener";
import { parseCodes, UNIVERSE_LABELS } from "../lib/study";

function scopeSummary(draft: ScreenerDraft) {
  return [
    draft.universe === "codes"
      ? `指定 ${parseCodes(draft.codes).length} 只`
      : UNIVERSE_LABELS[draft.universe],
    draft.industries,
    draft.boards.map((board) => BOARD_LABELS[board]).join("、"),
    draft.excludeSt && "排除 ST 与退市标记",
    draft.asOf || "最近完整交易日",
    draft.compareMode === "previous_session" && "对比前一交易日",
    draft.compareMode === "date" && `对比 ${draft.compareDate || "指定日期"}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function TrendScopeEditor({
  draft,
  onChange,
  industries,
  ref,
  defaultOpen = false,
  compareDates = true,
  fixed = false,
}: {
  draft: ScreenerDraft;
  onChange: (draft: ScreenerDraft) => void;
  industries?: TrendSearchResult["industries"];
  ref?: Ref<HTMLDetailsElement>;
  defaultOpen?: boolean;
  compareDates?: boolean;
  fixed?: boolean;
}) {
  const industryId = useId();
  const update = (changes: Partial<ScreenerDraft>) =>
    onChange({ ...draft, ...changes });
  return (
    <details className="rule-scope" ref={ref} open={defaultOpen}>
      <summary>
        <strong>
          <SlidersHorizontal size={16} />
          范围与日期
        </strong>
        <span>{scopeSummary(draft)}</span>
        <ChevronDown size={16} />
      </summary>
      <div className="rule-scope-inputs">
        <label>
          筛选范围
          <select
            disabled={fixed}
            value={draft.universe}
            onChange={(event) =>
              update({
                universe: event.target.value as ScreenerDraft["universe"],
              })
            }
          >
            {Object.entries(UNIVERSE_LABELS).map(([value, label]) => (
              <option value={value} key={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {draft.universe === "codes" ? (
          <label>
            股票代码
            <textarea
              disabled={fixed}
              value={draft.codes}
              onChange={(event) => update({ codes: event.target.value })}
              placeholder="填写 6 位代码，用逗号分隔"
              rows={2}
            />
          </label>
        ) : draft.universe === "personal" && !fixed ? (
          <Link className="small-link" to="/watchlist?tab=personal">
            管理个人池 <ArrowRight size={13} />
          </Link>
        ) : null}
        <label>
          行业
          <input
            disabled={fixed}
            list={industryId}
            aria-label="筛选行业"
            value={draft.industries}
            placeholder="多个用顿号分隔，名称含顿号时加双引号"
            onChange={(event) => update({ industries: event.target.value })}
          />
          <datalist id={industryId}>
            {industries?.map((industry) => (
              <option key={industry.name} value={industryToken(industry.name)}>
                {industry.total}只
              </option>
            ))}
          </datalist>
        </label>
        <label>
          截止日期
          <input
            type="date"
            aria-label="截止日期"
            value={draft.asOf}
            onChange={(event) => update({ asOf: event.target.value })}
          />
          <small>{fixed ? "调整日期会保留固定范围" : "留空使用最近完整交易日"}</small>
        </label>
        {compareDates && <label>
          两日对比
          <select
            aria-label="两日对比"
            value={draft.compareMode}
            onChange={(event) =>
              update({
                compareMode: event.target.value as ScreenerDraft["compareMode"],
              })
            }
          >
            <option value="none">不对比</option>
            <option value="previous_session">与上一交易日对比</option>
            <option value="date">指定对照日期</option>
          </select>
        </label>}
        {compareDates && draft.compareMode === "date" && (
          <label>
            对照日期
            <input
              type="date"
              value={draft.compareDate}
              max={draft.asOf || undefined}
              onChange={(event) => update({ compareDate: event.target.value })}
            />
          </label>
        )}
        <div className="board-picker" role="group" aria-label="上市板块">
          <span>上市板块</span>
          <button
            type="button"
            disabled={fixed}
            aria-pressed={!draft.boards.length}
            onClick={() => update({ boards: [] })}
          >
            不限
          </button>
          {(Object.keys(BOARD_LABELS) as Board[]).map((board) => {
            const active = draft.boards.includes(board);
            return (
              <button
                type="button"
                key={board}
                disabled={fixed}
                aria-pressed={active}
                onClick={() =>
                  update({
                    boards: active
                      ? draft.boards.filter((item) => item !== board)
                      : [...draft.boards, board],
                  })
                }
              >
                {BOARD_LABELS[board]}
              </button>
            );
          })}
        </div>
        <label className="trend-exclude-st">
          <input
            type="checkbox"
            disabled={fixed}
            checked={Boolean(draft.excludeSt)}
            onChange={(event) => update({ excludeSt: event.target.checked })}
          />
          排除当前简称含 ST 或退市标记的股票
        </label>
      </div>
    </details>
  );
}
