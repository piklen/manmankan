import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Database, Download, Play, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, type ProgramExample, type ProgramResult, type ResearchProgram } from "../api/client";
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
type Incoming = { program: ResearchProgram; result?: ProgramResult };
type Workspace = {
  draft: ProgramDraft;
  source?: string;
  parameter?: string;
  raw?: string;
  result?: ProgramResult;
  notice?: string;
  view?: ProgramView;
  incoming?: Incoming;
  replayed?: boolean;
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

const parameters = new Map<
  string,
  {
    label: string;
    hint: string;
    valid: (n: number) => boolean;
    formula: (n: number) => string;
  }
>([
  [
    "pullback",
    {
      label: "此前多少个交易日内出现突破",
      hint: "填写 1–360 之间的整数",
      valid: (n) => Number.isInteger(n) && n >= 1 && n <= 360,
      formula: (n) => `then(breakout, pullback, ${n})`,
    },
  ],
  [
    "peers",
    {
      label: "最低百分位",
      hint: "填写 0–100 之间的数值",
      valid: (n) => n >= 0 && n <= 100,
      formula: (n) => `rank >= ${n} and spread > 0`,
    },
  ],
  [
    "index",
    {
      label: "相对指数上穿幅度（百分点）",
      hint: "可填负数、零或正数",
      valid: Number.isFinite,
      formula: (n) => `cross_above(spread, ${n})`,
    },
  ],
]);

function parseProgram(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new Error("JSON 格式有误，请检查括号、引号和逗号。");
  }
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
    return previous ? { ...previous, incoming: { program: transfer } } : fromTrend(transfer);
  });
  useEffect(() => {
    if (!transfer) return;
    client.setQueryData(workspaceKey, workspace);
    void navigate(location.pathname, { replace: true, state: null });
  }, [client, location.pathname, navigate, transfer, workspace]);
  const { draft, source, raw, result, notice, incoming, replayed } = workspace;
  const follow = useTimelineFollow(draft.title);
  const file = useRef<HTMLInputElement>(null);
  const resultFile = useRef<HTMLInputElement>(null);
  const output = useRef<HTMLDivElement>(null);
  const json = useRef<HTMLDetailsElement>(null);
  const [sync, setSync] = useState(false);
  const [allExamples, setAllExamples] = useState(false);
  const selectedExample = examples.findIndex(e => e.id === source);
  const visibleExamples = allExamples ? examples : selectedExample >= 3
    ? [...examples.slice(0, 2), examples[selectedExample]!]
    : examples.slice(0, 3);
  const parameter = source ? parameters.get(source) : undefined;
  const issue =
    parameter && !draft.event ? `${parameter.label} · ${parameter.hint}` : programError(draft);
  const program = issue ? null : compileProgram(draft);
  const pendingJson = raw != null;
  const current =
    result &&
    !pendingJson &&
    program &&
    JSON.stringify(program) === JSON.stringify(compileProgram(programDraft(result.program)));
  const save = (next: Workspace) => {
    // 查询草稿和结果只留在这次应用会话，切换到个股页再返回时不重跑程序。
    client.setQueryData(workspaceKey, next);
    setWorkspace(next);
  };
  const change = (patch: Partial<Workspace>) => save({ ...workspace, notice: undefined, ...patch });
  const accept = (item: Incoming) => {
    setSync(false);
    if (json.current) json.current.open = false;
    if (item.result) {
      save({ draft: programDraft(item.program), result: item.result, replayed: true });
      requestAnimationFrame(() => output.current?.scrollIntoView?.({ block: "start" }));
    } else save(fromTrend(item.program));
  };
  const replay = useMutation({
    mutationFn: async (input: File) => {
      if (input.size > 64 * 1024 * 1024)
        throw new Error("结果文件超过 64 MiB。请在命令行缩小明细范围后重新导出完整结果。");
      const parsed = parseProgram(await input.text());
      if (!parsed || typeof parsed !== "object" || !("program" in parsed) || !("coverage" in parsed))
        throw new Error("请选择完整的研究程序结果 JSON。精简输出、单项报告和程序定义无法还原完整结果。");
      return api.replayProgram(parsed);
    },
    onSuccess: (data) => {
      const item = { program: data.program, result: data };
      if (pendingJson || result || incoming || JSON.stringify(draft) !== JSON.stringify(blank())) {
        change({ incoming: item });
      } else accept(item);
    },
  });
  const validate = useMutation({
    mutationFn: async (input: File | string | null) => {
      if (input === null) return api.validateProgram(program);
      if (typeof input !== "string") {
        if (input.size > 4 * 1024 * 1024)
          throw new Error("程序文件超过 4 MiB。请导入请求 JSON，检查是否误选了结果文件。");
        return api.validateProgram(parseProgram(await input.text()));
      }
      const parsed = parseProgram(input);
      // 编辑区不展开整份股票目录。只在校验本次编辑时补回，另行导入的文件独立处理。
      if (draft.frozenScope && parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        if ("frozen_scope" in parsed)
          throw new Error("要替换固定范围，请先放弃 JSON 修改并解除固定，或直接导入另一份程序。");
        return api.validateProgram({ ...parsed, frozen_scope: draft.frozenScope });
      }
      return api.validateProgram(parsed);
    },
    onSuccess: (checked, input) => {
      if (json.current) json.current.open = false;
      const imported = input !== null && typeof input !== "string";
      change({
        draft: programDraft(checked),
        raw: undefined,
        source: imported || raw != null ? undefined : source,
        parameter: imported || raw != null ? undefined : workspace.parameter,
        notice: imported ? "程序已在本机校验并载入，尚未运行。" : "校验通过，当前程序可以运行。",
      });
      setSync(false);
    },
  });
  const freeze = useMutation({
    mutationFn: api.freezeProgram,
    onSuccess: (fixed) => {
      change({ draft: programDraft(fixed) });
    },
  });
  const run = useMutation({
    mutationFn: api.runProgram,
    onSuccess: (data) => {
      change({ result: data, draft: programDraft(data.program), view: undefined, replayed: false });
      setSync(false);
      requestAnimationFrame(() => output.current?.scrollIntoView?.({ block: "start" }));
    },
  });
  const plan = useMutation({ mutationFn: api.planProgram });
  const busy = validate.isPending || freeze.isPending || plan.isPending || run.isPending || replay.isPending;
  const reset = () => {
    validate.reset();
    replay.reset();
    freeze.reset();
    plan.reset();
    run.reset();
  };
  const start = (example?: ProgramExample) => {
    reset();
    setSync(false);
    if (json.current) json.current.open = false;
    change({
      source: example?.id,
      parameter: "",
      raw: undefined,
      draft: example ? programDraft({ ...example.program, event: "" }) : blank(),
    });
  };
  return (
    <div className="program-page">
      <header className="page-heading">
        <div>
          <h1>研究程序</h1>
          <p>
            导入 AI 写好的程序，或从示例开始。已有结果可以查看证据，也可以
            <Link className="small-link" to="/studies/follow">
              追踪原名单
            </Link>
            。
          </p>
        </div>
        <div className="button-row">
          <Button variant="ghost" disabled={busy} onClick={() => start()}>
            新建空白
          </Button>
          <input
            type="file"
            accept=".json,application/json"
            hidden
            disabled={busy}
            aria-label="选择研究程序"
            ref={file}
            onChange={(e) => {
              const selected = e.target.files?.[0];
              e.target.value = "";
              if (selected) {
                reset();
                validate.mutate(selected);
              }
            }}
          />
          <Button variant="secondary" disabled={busy} onClick={() => file.current?.click()}>
            <Upload size={15} />
            导入程序
          </Button>
          <input
            type="file"
            accept=".json,application/json"
            hidden
            disabled={busy}
            aria-label="选择完整研究结果"
            ref={resultFile}
            onChange={(e) => {
              const selected = e.target.files?.[0];
              e.target.value = "";
              if (selected) {
                reset();
                replay.mutate(selected);
              }
            }}
          />
          <Button variant="secondary" disabled={busy} onClick={() => resultFile.current?.click()}
            title="在本机校验完整结果文件，不补数据、不运行">
            <Upload size={15} />
            {replay.isPending ? "正在校验结果" : "导入结果"}
          </Button>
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
      </header>
      {replay.error && <Notice error>{errorMessage(replay.error)}</Notice>}
      {source === "trend" && notice && <Notice>{notice}</Notice>}
      {incoming && (
        <Notice>
          <p>{incoming.result ? "外部结果文件" : "从趋势筛选带入"}「{incoming.program.title}」 · {incoming.program.as_of}。载入将替换当前草稿和结果。</p>
          <div className="button-row">
            <Button variant="secondary" disabled={busy} onClick={() => {
              reset();
              accept(incoming);
            }}>{incoming.result ? "载入文件结果" : "载入筛选条件"}</Button>
            <Button variant="ghost" disabled={busy} onClick={() => change({ incoming: undefined })}>保留当前草稿</Button>
          </div>
        </Notice>
      )}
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
        <button type="button" className="small-link program-more" aria-expanded={allExamples}
          onClick={() => setAllExamples(!allExamples)}>
          {allExamples ? "收起示例" : `查看全部 ${examples.length} 个示例`}
        </button>
      )}
      <div className="program-sheet">
        <fieldset disabled={busy || pendingJson}>
          <label className="program-title">
            程序名称
            <input
              value={draft.title}
              maxLength={120}
              onChange={(e) => {
                reset();
                change({ draft: { ...draft, title: e.target.value } });
              }}
            />
          </label>
          <div className="program-trigger">
            {parameter && (
              <label>
                {parameter.label}
                <input
                  type="number"
                  step={source === "pullback" ? "1" : "any"}
                  placeholder={parameter.hint}
                  value={workspace.parameter ?? ""}
                  onChange={(e) => {
                    reset();
                    const value = e.target.value;
                    const n = Number(value);
                    const event = value.trim() && parameter.valid(n) ? parameter.formula(n) : "";
                    change({ parameter: value, draft: { ...draft, event } });
                  }}
                />
              </label>
            )}
            <label>
              事件条件
              <textarea
                rows={1}
                spellCheck={false}
                maxLength={1024}
                className="program-expression"
                placeholder={
                  parameter
                    ? "填写参数生成公式，或直接改写为自定义事件"
                    : "输入自定义事件公式，或在下方粘贴 JSON"
                }
                value={draft.event}
                onChange={(e) => {
                  reset();
                  change({
                    source: undefined,
                    parameter: undefined,
                    draft: { ...draft, event: e.target.value },
                  });
                }}
              />
            </label>
          </div>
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
            update={(patch) => {
              reset();
              change({ draft: { ...draft, ...patch } });
            }}
          />
        </fieldset>
        <details ref={json} className="program-json">
          <summary>编辑程序 JSON</summary>
          {draft.frozenScope && (
            <p>此处已省略固定名单。校验、运行和下载时会保留名单。调整股票范围前请先解除固定。</p>
          )}
          <textarea
            rows={12}
            spellCheck={false}
            aria-label="程序 JSON"
            placeholder="粘贴研究程序 JSON，校验后应用到编辑器"
            value={raw ?? (program ? JSON.stringify({ ...program, frozen_scope: undefined }, null, 2) : "")}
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
        {source !== "trend" && notice && <Notice>{notice}</Notice>}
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
        {pendingJson ? (
          <p role="status">JSON 已修改，校验并应用后再运行。</p>
        ) : (
          issue && <p role={draft.event || workspace.parameter ? "alert" : "status"}>{issue}</p>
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
        {plan.data && <ProgramDataPlan plan={plan.data} />}
      </div>
      {run.isPending ? (
        <Loading>逐日核对条件和后续路径</Loading>
      ) : (
        result &&
        (current ? (
          <div ref={output} className="program-output">
            {replayed && <Notice>
              <strong>外部文件 · 未在本机复算</strong>　仅校验结果结构，无法证明数据和统计的真实性。
              当前展示文件中的结果。可在上方核对或编辑程序，再点击“运行程序”重新计算。
            </Notice>}
            <ProgramResults
              result={result}
              view={workspace.view}
              onView={(view) => change({ view })}
              onFollow={follow}
            />
          </div>
        ) : (
          <Notice>
            {replayed ? "程序已修改，已收起未复算的外部文件结果。" : "程序已修改，已收起上一次结果。"}
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => {
                reset();
                change({
                  draft: programDraft(result.program),
                  raw: undefined,
                  source: undefined,
                  parameter: undefined,
                });
              }}
            >
              {replayed ? "恢复导入结果" : "恢复上次运行"}
            </Button>
          </Notice>
        ))
      )}
    </div>
  );
}
