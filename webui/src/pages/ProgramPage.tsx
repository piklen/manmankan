import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Database, Download, FilePenLine, Play, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, type ProgramExample, type ProgramResult, type ResearchProgram } from "../api/client";
import { ProgramEvent, parameters } from "../components/ProgramEvent";
import {
  LocalPrograms,
  ProgramImport,
  ProgramPaste,
  importNames,
  parseProgram,
  readProgramFile,
  type Incoming,
  type ProgramSource,
} from "../components/ProgramImport";
import { ProgramEditor } from "../components/ProgramEditor";
import { ProgramDataPlan } from "../components/ProgramDataPlan";
import { ProgramResults, type ProgramView } from "../components/ProgramResults";
import { Button, Loading, Notice } from "../components/ui";
import { downloadJson } from "../lib/download";
import { useTimelineFollow } from "../lib/follow";
import { errorMessage } from "../lib/format";
import { compileProgram, programDraft, programError, type ProgramDraft } from "../lib/program";
import "../styles/program.css";

const workspaceKey = ["program-workspace"];
type Workspace = {
  draft: ProgramDraft;
  source?: string;
  parameter?: string;
  raw?: string;
  result?: ProgramResult;
  notice?: string;
  view?: ProgramView;
  incoming?: Incoming;
  replayed?: "local" | "file";
  editing?: boolean;
  modified?: boolean;
};

function fromTrend(program: ResearchProgram): Workspace {
  const target = program.analysis?.audit
    ? "基础事件覆盖有行情的股票日，在条件贡献里看全部通过的数量。"
    : "所有条件同时成立时才命中。";
  return {
    draft: programDraft(program),
    source: "trend",
    notice: `已带入 ${program.as_of} 的原筛选范围和条件，尚未运行。${target} 默认只看截止日，可延长历史范围并添加后续窗口。`,
  };
}

function blank() {
  return programDraft({
    title: "自定义研究",
    universe: "all",
    exclude_st: false,
    swing_reversal_pct: 5,
    lookback_days: 60,
    sample_policy: "first",
    detail_limit: 200,
    detail_offset: 0,
    metrics: {},
    rules: {},
    event: "",
  });
}

export function ProgramPage() {
  const examples = useQuery({
    queryKey: ["program-examples"],
    queryFn: api.programExamples,
    staleTime: Infinity,
    retry: false,
  });
  return (
    <>
      {examples.error && (
        <Notice error>
          {errorMessage(examples.error)}
          <Button variant="ghost" onClick={() => void examples.refetch()}>
            重新读取
          </Button>
        </Notice>
      )}
      <Editor examples={examples.data ?? []} />
    </>
  );
}

function Editor({ examples }: { examples: ProgramExample[] }) {
  const client = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const transfer = location.state?.trendProgram as ResearchProgram | undefined;
  // 用户可能长时间停在个股页。仅保留这一份工作区，关闭网页即释放。
  useEffect(() => {
    client.setQueryDefaults(workspaceKey, { gcTime: Infinity });
  }, [client]);
  const [workspace, setWorkspace] = useState<Workspace>(() => {
    const previous = client.getQueryData<Workspace>(workspaceKey);
    if (!transfer) return previous ?? { draft: blank() };
    return previous ? { ...previous, incoming: { kind: "trend", program: transfer } } : fromTrend(transfer);
  });
  useEffect(() => {
    if (!transfer) return;
    client.setQueryData(workspaceKey, workspace);
    void navigate(location.pathname, { replace: true, state: null });
  }, [client, location.pathname, navigate, transfer, workspace]);
  const { draft, source, raw, result, notice, incoming, replayed } = workspace;
  const follow = useTimelineFollow(draft.title);
  const top = useRef<HTMLDivElement>(null);
  const feedback = useRef<HTMLDivElement>(null);
  const [panel, setPanel] = useState<"local" | "paste">();
  const [showJson, setShowJson] = useState(raw != null);
  const [showExamples, setShowExamples] = useState(
    !source && !result && !workspace.modified && !draft.event && raw == null,
  );
  const [sync, setSync] = useState(false);
  const [allExamples, setAllExamples] = useState(false);
  const visibleExamples = allExamples ? examples : examples.slice(0, 3);
  const parameter = source ? parameters.get(source) : undefined;
  const issue = useMemo(
    () => (parameter && !draft.event ? `${parameter.label} · ${parameter.hint}` : programError(draft)),
    [draft, parameter],
  );
  const program = useMemo(() => (issue ? null : compileProgram(draft)), [draft, issue]);
  const pendingJson = raw != null;
  // 大文件只在用户打开 JSON 编辑器时展开。修改条件立即隐藏旧结果，显式恢复才重新关联。
  const preview = useMemo(
    () =>
      showJson && !pendingJson && program
        ? JSON.stringify({ ...program, frozen_scope: undefined }, null, 2)
        : "",
    [program, showJson, pendingJson],
  );
  const current = result && !workspace.modified && !pendingJson;
  const reviewing = current && !workspace.editing;
  const hasDraft = Boolean(source || result || workspace.modified || draft.event || pendingJson);
  const goTop = () => requestAnimationFrame(() => top.current?.scrollIntoView?.({ block: "start" }));
  const showFeedback = () =>
    requestAnimationFrame(() => feedback.current?.scrollIntoView?.({ block: "nearest" }));
  const save = (next: Workspace) => {
    // 查询草稿和结果只留在这次应用会话，切换到个股页再返回时不重跑程序。
    setWorkspace(client.setQueryData<Workspace>(workspaceKey, next) ?? next);
  };
  const change = (patch: Partial<Workspace>) => save({ ...workspace, notice: undefined, ...patch });
  const accept = (item: Incoming) => {
    setSync(false);
    setShowJson(false);
    setShowExamples(false);
    if (item.kind === "trend") save(fromTrend(item.program));
    else
      save({
        draft: programDraft(item.program),
        result: item.result,
        replayed: item.kind === "definition" ? undefined : item.kind,
        notice: item.result ? undefined : "程序已在本机校验并载入，尚未运行。",
      });
    goTop();
  };
  const upload = useMutation({
    mutationFn: readProgramFile,
    onSuccess: (item) => {
      setPanel(undefined);
      if (hasDraft || incoming) change({ incoming: item });
      else accept(item);
    },
  });
  const validate = useMutation({
    mutationFn: async (input: string | null) => {
      if (input === null) return api.validateProgram(program);
      const parsed = parseProgram(input);
      // 编辑区不展开整份股票目录。只在校验本次编辑时补回，另行导入的文件独立处理。
      if (draft.frozenScope && parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        if ("frozen_scope" in parsed)
          throw new Error("要替换固定范围，请先放弃 JSON 修改并解除固定，或直接导入另一份程序。");
        return api.validateProgram({ ...parsed, frozen_scope: draft.frozenScope });
      }
      return api.validateProgram(parsed);
    },
    onSuccess: (checked) => {
      setShowJson(false);
      change({
        draft: programDraft(checked),
        raw: undefined,
        modified: pendingJson || workspace.modified,
        source: pendingJson ? undefined : source,
        parameter: pendingJson ? undefined : workspace.parameter,
        notice: "校验通过，当前程序可以运行。",
      });
      setSync(false);
      goTop();
    },
    onError: showFeedback,
  });
  const freeze = useMutation({
    mutationFn: api.freezeProgram,
    onError: showFeedback,
    onSuccess: (fixed) => {
      change({ draft: programDraft(fixed), modified: true });
    },
  });
  const run = useMutation({
    mutationFn: api.runProgram,
    onError: showFeedback,
    onSuccess: (data) => {
      change({
        result: data,
        draft: programDraft(data.program),
        view: undefined,
        replayed: undefined,
        editing: false,
        modified: false,
      });
      setShowJson(false);
      setSync(false);
      goTop();
    },
  });
  const plan = useMutation({ mutationFn: api.planProgram, onSettled: showFeedback });
  const busy =
    validate.isPending || freeze.isPending || plan.isPending || run.isPending || upload.isPending;
  const reset = () => {
    validate.reset();
    upload.reset();
    freeze.reset();
    plan.reset();
    run.reset();
  };
  const start = (example?: ProgramExample) => {
    reset();
    setSync(false);
    setShowJson(false);
    setShowExamples(false);
    setAllExamples(false);
    setPanel(undefined);
    change({
      source: example?.id,
      modified: !!result,
      editing: true,
      incoming: undefined,
      parameter: "",
      raw: undefined,
      draft: example ? programDraft({ ...example.program, event: "" }) : blank(),
    });
    goTop();
  };
  const update = (patch: Partial<ProgramDraft>, meta?: Partial<Workspace>) => {
    reset();
    change({ draft: { ...draft, ...patch }, modified: true, ...meta });
  };
  const read = (input: ProgramSource) => {
    reset();
    upload.mutate(input);
  };
  const showEditor = () => {
    reset();
    change({ editing: true });
    goTop();
  };
  const showResult = () => {
    if (!result) return;
    reset();
    setSync(false);
    setShowJson(false);
    change({
      editing: false,
      ...(!current && {
        draft: programDraft(result.program),
        raw: undefined,
        modified: false,
        source: undefined,
        parameter: undefined,
      }),
    });
    goTop();
  };
  const listExamples = !reviewing && showExamples;
  return (
    <div className="program-page" ref={top}>
      <header className="page-heading">
        <div>
          <h1>研究程序</h1>
          <p>
            {reviewing
              ? "查看当次证据，或调整条件后重跑。"
              : "可直接导入 AI 提供的程序或完整结果，也可以从示例开始。"}
            <Link className="small-link" to="/studies/follow">
              追踪原名单
            </Link>
          </p>
        </div>
        <div className="button-row">
          {reviewing && (
            <Button disabled={busy} onClick={showEditor}>
              <FilePenLine size={15} />
              编辑程序
            </Button>
          )}
          <ProgramImport
            busy={busy}
            loading={upload.isPending}
            read={read}
            panel={panel}
            toggle={(name) => {
              reset();
              setPanel(name === panel ? undefined : name);
            }}
          />
        </div>
      </header>
      {panel === "paste" && (
        <ProgramPaste
          busy={busy}
          read={read}
          cancel={() => {
            setPanel(undefined);
            upload.reset();
          }}
        />
      )}
      {panel === "local" && (
        <LocalPrograms
          busy={busy}
          read={read}
          close={() => {
            setPanel(undefined);
            upload.reset();
          }}
        />
      )}
      {upload.error && <Notice error>{errorMessage(upload.error)}</Notice>}
      {notice && <Notice>{notice}</Notice>}
      {incoming && (
        <Notice>
          <p>
            {importNames[incoming.kind][0]}「{incoming.program.title}」
            {incoming.program.as_of && ` · ${incoming.program.as_of}`}。载入将替换当前草稿和结果。
          </p>
          <div className="button-row">
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => {
                reset();
                accept(incoming);
              }}
            >
              {importNames[incoming.kind][1]}
            </Button>
            <Button variant="ghost" disabled={busy} onClick={() => change({ incoming: undefined })}>
              保留当前草稿
            </Button>
          </div>
        </Notice>
      )}
      {reviewing ? (
        <div className="program-output">
          {replayed && (
            <Notice>
              {replayed === "file" ? (
                <>
                  <strong>外部文件 · 未在本机复算</strong>　仅校验结果结构，无法证明数据和统计的真实性。
                </>
              ) : (
                <>
                  <strong>本机研究 · 尚未复算</strong>　正在查看保存时的结果。
                </>
              )}
              点击“编辑程序”核对条件，可按原截止日重新运行。
            </Notice>
          )}
          <ProgramResults
            result={result}
            view={workspace.view}
            onView={(view) => change({ view })}
            onFollow={follow}
          />
        </div>
      ) : (
        <>
          {result && (
            <div className="program-return">
              <span>
                {current
                  ? "条件未变，可以直接返回结果。"
                  : replayed
                    ? "程序已修改，已收起未复算的导入结果。"
                    : "程序已修改，已收起上一次结果。"}
              </span>
              <Button variant="secondary" disabled={busy} onClick={showResult}>
                {current ? "查看结果" : replayed ? "恢复导入结果" : "恢复上次运行"}
              </Button>
            </div>
          )}
          <div className="program-example-heading">
            {listExamples && examples.length > 0 ? <h2>从示例开始</h2> : <h2>研究设置</h2>}
            {examples.length > 0 && (
              <button
                type="button"
                className="small-link"
                aria-expanded={showExamples}
                disabled={busy || pendingJson}
                onClick={() => {
                  setShowExamples(!showExamples);
                  setAllExamples(!showExamples);
                }}
              >
                {showExamples ? "收起示例" : "切换示例"}
              </button>
            )}
            <Button variant="ghost" disabled={busy} onClick={() => start()}>
              <Plus size={15} />
              新建空白
            </Button>
          </div>
          {listExamples && examples.length > 0 && (
            <>
              <div className="program-examples" role="group" aria-label="选择研究示例">
                {visibleExamples.map((item) => (
                  <button
                    type="button"
                    key={item.id}
                    disabled={busy}
                    aria-pressed={item.id === source}
                    onClick={() => start(item)}
                  >
                    <strong>{item.title}</strong>
                    <span>{item.description}</span>
                  </button>
                ))}
              </div>
              {examples.length > 3 && (
                <button
                  type="button"
                  className="small-link program-more"
                  aria-expanded={allExamples}
                  onClick={() => setAllExamples(!allExamples)}
                >
                  {allExamples ? "只看常用示例" : `查看全部 ${examples.length} 个示例`}
                </button>
              )}
            </>
          )}
          <div className="program-sheet program-definition">
            <fieldset disabled={busy || pendingJson}>
              <div className="program-name">
                <label className="program-title">
                  程序名称
                  <input
                    value={draft.title}
                    maxLength={120}
                    onChange={(e) => update({ title: e.target.value })}
                  />
                </label>
                <Button
                  variant="secondary"
                  disabled={busy || !program || pendingJson}
                  title="包含所选范围与代码，仅在本机下载"
                  onClick={() => downloadJson(program, "program.json")}
                >
                  <Download size={15} />
                  下载程序
                </Button>
              </div>
              <ProgramEvent
                source={source}
                value={draft.event}
                parameterValue={workspace.parameter}
                update={(event, next) =>
                  update(
                    { event },
                    {
                      parameter: next,
                      source: next == null && parameter ? undefined : source,
                    },
                  )
                }
              />
              <ProgramEditor
                key={source ?? "custom"}
                draft={draft}
                freezing={freeze.isPending}
                onFreeze={
                  program && !pendingJson
                    ? () => {
                        reset();
                        freeze.mutate(program);
                      }
                    : undefined
                }
                update={update}
              />
            </fieldset>
            <details
              open={showJson}
              className="program-json"
              onToggle={(e) => setShowJson(e.currentTarget.open)}
            >
              <summary
                onClick={(event) => {
                  event.preventDefault();
                  setShowJson(!showJson);
                }}
              >
                编辑程序 JSON
              </summary>
              {draft.frozenScope && (
                <p>此处已省略固定名单。校验、运行和下载时会保留名单。调整股票范围前请先解除固定。</p>
              )}
              <textarea
                rows={12}
                spellCheck={false}
                aria-label="程序 JSON"
                placeholder="粘贴研究程序 JSON，校验后应用到编辑器"
                value={raw ?? preview}
                disabled={busy}
                onChange={(e) => {
                  reset();
                  change({ raw: e.target.value });
                }}
              />
              <div className="button-row">
                <Button
                  variant="secondary"
                  disabled={!pendingJson || busy}
                  onClick={() => {
                    reset();
                    change({ raw: undefined });
                  }}
                >
                  放弃 JSON 修改
                </Button>
              </div>
            </details>
            <div ref={feedback} className="program-feedback">
              {validate.error && <Notice error>{errorMessage(validate.error)}</Notice>}
              {freeze.error && (
                <Notice error>
                  {errorMessage(freeze.error)} <Link to="/data">检查数据来源</Link>
                </Notice>
              )}
              {plan.error && (
                <Notice error>
                  {errorMessage(plan.error)} <Link to="/data">检查数据来源</Link>
                </Notice>
              )}
              {run.error && (
                <Notice error>
                  {errorMessage(run.error)} <Link to="/data">检查数据来源</Link>
                </Notice>
              )}
              {plan.data && <ProgramDataPlan plan={plan.data} />}
            </div>
            <div className="program-toolbar">
              {pendingJson ? (
                <p role="status">JSON 已修改，校验并应用后再运行。</p>
              ) : (
                issue && (
                  <p role={draft.event || workspace.parameter ? "alert" : "status"}>
                    {issue === "请填写事件条件。" ? "点选基础事件或自行填写条件，确认范围后运行。" : issue}
                  </p>
                )
              )}
              <div className="program-actions">
                <label>
                  <input
                    type="checkbox"
                    disabled={busy || pendingJson}
                    checked={sync}
                    onChange={(e) => setSync(e.target.checked)}
                  />
                  本次联网补齐缺失行情
                </label>
                <Button
                  variant="secondary"
                  disabled={busy || (!pendingJson && !program)}
                  onClick={() => {
                    reset();
                    validate.mutate(raw ?? null);
                  }}
                >
                  <Check size={16} />
                  {validate.isPending ? "校验中" : pendingJson ? "校验并应用" : "校验程序"}
                </Button>
                <Button
                  variant="secondary"
                  title="仅检查本机数据，不补行情，也不运行程序"
                  disabled={busy || !program || pendingJson}
                  onClick={() => {
                    if (!program) return;
                    reset();
                    plan.mutate(program);
                  }}
                >
                  <Database size={16} />
                  {plan.isPending ? "正在检查" : "检查数据"}
                </Button>
                <Button
                  disabled={busy || !program || pendingJson}
                  onClick={() => {
                    if (!program) return;
                    reset();
                    run.mutate({ program, sync });
                  }}
                >
                  <Play size={16} />
                  {run.isPending ? "正在运行" : "运行程序"}
                </Button>
              </div>
              {sync && <p>会向配置的数据源按交易日请求缺失行情，大范围查询可能耗时较长。</p>}
              {run.isPending && <Loading>逐日核对条件和后续路径</Loading>}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
