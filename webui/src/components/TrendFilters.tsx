import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Bookmark,
  Columns2,
  Filter,
  Plus,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  api,
  type StudyCondition,
  type TrendSearchResult,
} from "../api/client";
import { errorMessage } from "../lib/format";
import {
  blankCondition,
  screenDraftToQuery,
  screenInputError,
  screenQueryToDraft,
  type ColumnDraft,
  type ScreenerDraft,
} from "../lib/screener";
import { FIELDS, SWING_FIELDS } from "../lib/study";
import { Button, Notice } from "./ui";
import { SwingSettings } from "./SwingSettings";
import { TrendConditionBuilder } from "./TrendConditionBuilder";
import { TrendMetricLibrary } from "./TrendMetricLibrary";

import { TrendScopeEditor } from "./TrendScopeEditor";

function DisplayColumns({
  columns,
  onChange,
}: {
  columns: ColumnDraft[];
  onChange: (columns: ColumnDraft[]) => void;
}) {
  return (
    <div className="display-columns" role="group" aria-label="结果展示列">
      <select
        aria-label="添加展示列"
        value=""
        disabled={columns.length >= 12}
        onChange={(event) => {
          const field = event.target.value as ColumnDraft["field"];
          onChange([...columns, { field, window: "" }]);
        }}
      >
        <option value="" disabled>
          ＋ 添加展示列
        </option>
        {Object.entries(FIELDS).map(
          ([key, meta]) =>
            key !== "shape_distance" && (
              <option
                key={key}
                value={key}
                disabled={
                  !meta.window && columns.some((item) => item.field === key)
                }
              >
                {meta.label}
              </option>
            ),
        )}
      </select>
      {!columns.length && <span>只看数值，不参与筛选</span>}
      {columns.map((column, index) => {
        const meta = FIELDS[column.field];
        return (
          <div key={`${column.field}-${index}`}>
            {meta.window && (
              <>
                {column.field === "min_segment_return_pct" && "每段"}
                <input
                  aria-label={`展示列 ${index + 1} 观察窗口`}
                  type="number"
                  min={column.field === "return_ex_top2_pct" ? 3 : 2}
                  max={360}
                  placeholder="天数"
                  value={column.window}
                  onChange={(event) =>
                    onChange(
                      columns.map((item, i) =>
                        i === index
                          ? { ...item, window: event.target.value }
                          : item,
                      ),
                    )
                  }
                />
                日
              </>
            )}
            {meta.label}
            <button
              type="button"
              className="icon-button"
              aria-label={`移除展示列 ${index + 1} ${meta.label}`}
              onClick={() => onChange(columns.filter((_, i) => i !== index))}
            >
              <X size={14} />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export function TrendFilters({
  draft,
  result,
  busy,
  onChange,
  onRun,
  onImport,
  onFeedback,
}: {
  draft: ScreenerDraft;
  result?: TrendSearchResult;
  busy: boolean;
  onChange: (draft: ScreenerDraft) => void;
  onRun: () => void;
  onImport: (file: File) => void;
  onFeedback: (message: string) => void;
}) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const scope = useRef<HTMLDetailsElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const [adding, setAdding] = useState(false);
  const [savedOpen, setSavedOpen] = useState(false);
  const [saveTitle, setSaveTitle] = useState<string | null>(null);
  const count = draft.conditions.length;
  const validation = screenInputError(draft);
  const choosing = adding || (!count && !result && !busy);
  const saved = useQuery({
    queryKey: ["saved-trends"],
    queryFn: api.savedTrends,
    staleTime: Infinity,
    retry: false,
  });
  const save = useMutation({
    mutationFn: () =>
      api.saveTrend(saveTitle!.trim(), screenDraftToQuery(draft)),
    onSuccess: (item) => {
      void client.invalidateQueries({ queryKey: ["saved-trends"] });
      setSaveTitle(null);
      onFeedback(`已保存筛选「${item.title}」。`);
    },
  });
  const remove = useMutation({
    mutationFn: api.deleteSavedTrend,
    onSuccess: () => client.invalidateQueries({ queryKey: ["saved-trends"] }),
  });
  const update = (changes: Partial<ScreenerDraft>) => {
    onFeedback("");
    onChange({ ...draft, ...changes });
  };
  const addMetrics = (fields: StudyCondition["field"][]) => {
    const id = Math.max(0, ...draft.conditions.map((item) => item.id)) + 1;
    update({
      conditions: [
        ...draft.conditions,
        ...fields.map((field, index) => blankCondition(id + index, field)),
      ],
    });
    setAdding(false);
    requestAnimationFrame(() =>
      document
        .getElementById(`trend-rule-${id}`)
        ?.querySelector("input")
        ?.focus(),
    );
  };
  const canRun = !validation && !busy && !save.isPending;
  const hasReference = draft.conditions.some(
    (item) => item.field === "shape_distance",
  );
  return (
    <section className="screener-editor" aria-label="筛选条件">
      <div className="trend-heading">
        <h1>趋势筛选</h1>
        <input
          hidden
          ref={file}
          type="file"
          accept=".json,application/json"
          aria-label="选择筛选结果文件"
          onChange={(event) => {
            const selected = event.target.files?.[0];
            event.target.value = "";
            if (selected) onImport(selected);
          }}
        />
        <Button
          variant="secondary"
          disabled={busy || save.isPending}
          title="选择网页或 kan trend 的完整结果、--summary JSON。只在本机校验，不会自动筛选或上传到外部。"
          onClick={() => file.current?.click()}
        >
          <Upload size={15} />
          导入结果复筛
        </Button>
        <Button
          variant="secondary"
          disabled={hasReference || !canRun}
          title={
            hasReference
              ? "形态参照暂不支持对照"
              : validation || "将当前范围和条件带入对照"
          }
          onClick={() =>
            navigate("/experiments", {
              state: { query: screenDraftToQuery(draft) },
            })
          }
        >
          <Columns2 size={15} />
          对照条件
        </Button>
        <Button
          variant="secondary"
          aria-expanded={savedOpen}
          onClick={() => setSavedOpen(!savedOpen)}
        >
          <Bookmark size={15} />
          已存筛选{saved.data?.length ? `（${saved.data.length}）` : ""}
        </Button>
      </div>
      {savedOpen && (
        <div className="saved-trends">
          {saved.data?.map((item) => (
            <div key={item.id}>
              <button
                type="button"
                disabled={busy || save.isPending}
                onClick={() => {
                  onChange(screenQueryToDraft(item.query, true));
                  setAdding(false);
                  setSavedOpen(false);
                  setSaveTitle(null);
                  onFeedback(`已载入「${item.title}」，确认条件后再开始筛选。`);
                }}
              >
                {item.title}
                <small>{item.query.as_of ?? "最近完整交易日"}</small>
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label={`删除筛选 ${item.title}`}
                disabled={remove.isPending}
                onClick={() => {
                  if (window.confirm(`删除已存筛选「${item.title}」？`))
                    remove.mutate(item.id);
                }}
              >
                <Trash2 size={15} />
              </button>
            </div>
          ))}
          {saved.isLoading
            ? "正在读取已存筛选"
            : !saved.data?.length &&
              !saved.error &&
              "填写条件后，点击「保存筛选」即可在这里再次使用。"}
        </div>
      )}
      {save.error || remove.error || saved.error ? (
        <Notice error>
          {errorMessage(save.error || remove.error || saved.error)}
        </Notice>
      ) : null}
      <div className="trend-settings">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!canRun) return;
            if (scope.current) scope.current.open = false;
            setAdding(false);
            setSavedOpen(false);
            setSaveTitle(null);
            onRun();
          }}
        >
          <fieldset disabled={busy || save.isPending}>
            <TrendScopeEditor
              ref={scope}
              draft={draft}
              onChange={update}
              industries={result?.industries}
            />
            <div className="rule-editor-title">
              <h2>{count ? `筛选条件 · ${count} 项` : "选择指标"}</h2>
              {draft.literal && <span>按原始条件逐条比较</span>}
              {count > 1 && (
                <>
                  <span>同时满足</span>
                  <button
                    type="button"
                    className="small-link"
                    onClick={() => {
                      update({
                        literal: false,
                        conditions: [],
                        referenceDate: "",
                        referenceSymbol: "",
                        swingReversal: draft.columns.some((item) =>
                          SWING_FIELDS.has(item.field),
                        )
                          ? draft.swingReversal
                          : "5",
                      });
                      setAdding(true);
                      setSaveTitle(null);
                    }}
                  >
                    清空条件
                  </button>
                </>
              )}
            </div>
            <TrendConditionBuilder
              literal={draft.literal}
              conditions={draft.conditions}
              onChange={(conditions) => {
                update({
                  conditions,
                  literal: Boolean(conditions.length && draft.literal),
                });
                if (!conditions.length) {
                  setAdding(true);
                  setSaveTitle(null);
                }
              }}
            />
            {[...draft.conditions, ...draft.columns].some(
              (item) => item.field && SWING_FIELDS.has(item.field),
            ) && (
              <SwingSettings
                value={draft.swingReversal}
                onChange={(swingReversal) => update({ swingReversal })}
              />
            )}
            {hasReference && (
              <div className="trend-reference">
                <label>
                  参照股票
                  <input
                    value={draft.referenceSymbol}
                    maxLength={6}
                    placeholder="6 位股票代码"
                    onChange={(event) =>
                      update({ referenceSymbol: event.target.value })
                    }
                  />
                </label>
                <label>
                  参照截止日
                  <input
                    type="date"
                    value={draft.referenceDate}
                    onChange={(event) =>
                      update({ referenceDate: event.target.value })
                    }
                  />
                </label>
                <p className="field-hint">
                  按归一收盘路径的均方根距离比较，形态相似不代表后续走势相同。形态参照暂不支持对照。
                </p>
              </div>
            )}
            {choosing && (
              <TrendMetricLibrary
                count={count}
                onPick={addMetrics}
                onClose={count || result ? () => setAdding(false) : undefined}
              />
            )}
            <DisplayColumns
              columns={draft.columns}
              onChange={(columns) => update({ columns })}
            />
            <div className="screen-filter-actions">
              {!choosing && (
                <Button
                  variant="secondary"
                  type="button"
                  disabled={count >= 12}
                  onClick={() => setAdding(true)}
                >
                  <Plus size={16} />
                  添加指标
                </Button>
              )}
              <span className="field-hint" aria-live="polite">
                {validation ||
                  (!count && !result && "不设条件时，可按代码浏览整个范围。")}
              </span>
              {(count > 0 || draft.columns.length > 0) && (
                <Button
                  variant="secondary"
                  type="button"
                  disabled={!canRun}
                  onClick={() => setSaveTitle(saveTitle === null ? "" : null)}
                >
                  <Bookmark size={15} />
                  保存筛选
                </Button>
              )}
              <Button type="submit" disabled={!canRun}>
                {count ? <Filter size={15} /> : null}
                {busy ? "正在读取" : count ? "开始筛选" : "浏览当前范围"}
                {!count && <ArrowRight size={15} />}
              </Button>
            </div>
          </fieldset>
        </form>
        {saveTitle !== null && (
          <form
            className="save-screen-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (saveTitle.trim() && canRun) save.mutate();
            }}
          >
            <input
              autoFocus
              aria-label="筛选名称"
              value={saveTitle}
              maxLength={120}
              disabled={save.isPending}
              onChange={(event) => setSaveTitle(event.target.value)}
              placeholder="给筛选条件起个名字"
            />
            <Button type="submit" disabled={!saveTitle.trim() || !canRun}>
              确认保存
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={save.isPending}
              onClick={() => setSaveTitle(null)}
            >
              取消
            </Button>
          </form>
        )}
      </div>
    </section>
  );
}
