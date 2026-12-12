import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Play, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { FollowResults } from "../components/FollowResults";
import { Button, Loading, Notice } from "../components/ui";
import { errorMessage } from "../lib/format";
import {
  changeLabels, followKey, initialFollow, type Change, type FollowInput, type FollowWorkspace,
} from "../lib/follow";
import { pathWindows, pathWindowsError } from "../lib/program";
import "../styles/program.css";
import "../styles/follow.css";

const isRecord = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

async function readResult(file: File) {
  if (file.size > 64 * 1024 * 1024)
    throw new Error("文件超过 64 MiB，请用 --summary 导出精简结果，或在命令行追踪。");
  let result: unknown;
  try {
    result = JSON.parse(await file.text());
  } catch {
    throw new Error("无法读取 JSON，请重新选择结果文件。");
  }
  if (!isRecord(result)) throw new Error("需要完整结果或摘要 JSON，不能直接传入代码列表。");
  const experiment = Array.isArray(result.variants);
  const choices = experiment
    ? result.variants
    : isRecord(result.analysis)
      ? result.analysis.comparisons
      : null;
  const groups = Array.isArray(choices)
    ? choices.flatMap((item) =>
        isRecord(item) && typeof item.name === "string" && item.name ? [item.name] : [],
      )
    : [];
  if (experiment && !groups.length) throw new Error("未找到实验分组，请检查是否为条件对照的结果文件。");
  const timeline = !experiment && isRecord(result.analysis) && result.analysis.timeline;
  const days = Array.isArray(timeline)
    ? timeline.flatMap((item) =>
        isRecord(item) && typeof item.date === "string" && isRecord(item.codes) ? [item.date] : [],
      ).reverse()
    : [];
  return { result, experiment, groups, days };
}

export function FollowPage() {
  const client = useQueryClient();
  const [state, setState] = useState<FollowWorkspace>(
    () => client.getQueryData<FollowWorkspace>(followKey) ?? initialFollow,
  );
  const { input, source, result } = state;
  const [sync, setSync] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const output = useRef<HTMLDivElement>(null);
  const save = (patch: Partial<FollowWorkspace>) => {
    const next = { ...state, ...patch };
    client.setQueryData(followKey, next);
    setState(next);
  };
  const run = useMutation({
    mutationFn: api.followMatches,
    onSuccess: (data) => {
      save({ result: data });
      setSync(false);
      requestAnimationFrame(() => output.current?.scrollIntoView?.({ block: "start" }));
    },
  });
  const edit = (patch: Partial<FollowWorkspace>) => {
    run.reset();
    save({ ...patch, result: undefined });
  };
  const load = async (file: File, group = "", day = "", change: Change = "matched") => {
    setLoading(true);
    setError("");
    setSync(false);
    let opened: FollowInput | undefined;
    try {
      // 仅识别可选分组。股票和原日期只采用本机服务核验后的结果。
      const { result, experiment, groups, days } = await readResult(file);
      opened = { file, group, groups, experiment, days, day, change };
      const source = experiment && !group ? undefined : await api.programSource(
        day ? { result, from_day: day, from_change: change } : { result, group: group || null },
      );
      edit({ input: opened, source, origin: undefined });
    } catch (e) {
      edit({ input: opened, source: undefined, origin: undefined });
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  };
  const windows = pathWindows(state.windows);
  const benchmark = state.benchmark.trim().toUpperCase() || null;
  const issue =
    source && state.asOf && state.asOf < source.event_date
      ? "观察截止日不能早于事件日。"
      : benchmark && !/^(?:\d{6}\.(?:SH|SZ|BJ)|ETF:\d{6}\.(?:SH|SZ))$/.test(benchmark)
        ? "指数请填写代码和市场，如 000300.SH。场内基金请加 ETF: 前缀，如 ETF:510300.SH。"
        : pathWindowsError(windows);
  const busy = loading || run.isPending;
  return (
    <div className="program-page follow-page">
      <header className="page-heading">
        <div>
          <h1>追踪原名单</h1>
          <p>固定所选名单和事件日，核对之后的行情。原条件不会重新运行。</p>
        </div>
      </header>
      <div className="program-sheet">
        <fieldset disabled={busy}>
          <div className="follow-input">
            <input
              type="file"
              hidden
              accept=".json,application/json"
              aria-label="原结果文件"
              ref={fileInput}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void load(file);
              }}
            />
            <Button variant={input ? "secondary" : "primary"} onClick={() => fileInput.current?.click()}>
              <Upload size={16} />
              {input ? "更换结果文件" : "选择结果文件"}
            </Button>
            {input && <span>{input.file.name}</span>}
            {state.origin && (
              <span>{state.origin} · <Link to="/studies/program">返回逐日变化</Link></span>
            )}
            {input && input.groups.length > 0 && (
              <label>
                追踪分组
                <select value={input.group} onChange={(e) => void load(input.file, e.target.value)}>
                  <option value="">{input.experiment ? "请选择实验组" : "主事件"}</option>
                  {input.groups.map((group, i) => (
                    <option key={i} value={group}>
                      {group}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {input && input.days.length > 0 && !input.group && (
              <>
                <label>
                  名单日期
                  <select value={input.day} onChange={(e) => void load(input.file, "", e.target.value)}>
                    <option value="">原截止日</option>
                    {input.days.map((day, index) => <option key={index} value={day}>{day}</option>)}
                  </select>
                </label>
                {input.day && (
                  <label>
                    名单变化
                    <select
                      value={input.change}
                      onChange={(e) => void load(input.file, "", input.day, e.target.value as Change)}
                    >
                      {Object.entries(changeLabels).map(([key, label]) => (
                        <option key={key} value={key}>{label}</option>
                      ))}
                    </select>
                  </label>
                )}
              </>
            )}
          </div>
          <p>
            支持趋势筛选、研究程序或条件对照的完整结果及摘要 JSON。另选日期需要含逐日名单的完整结果。
            点击「运行追踪」才读取行情。
          </p>
          {error && <Notice error>{error}</Notice>}
          {loading ? (
            <Loading>核对原名单</Loading>
          ) : (
            source && (
              <>
                <details className="program-dates">
                  <summary>
                    事件日 {source.event_date} · 固定 {source.codes.length} 只股票 · 查看代码
                  </summary>
                  <p>{source.codes.join("、")}</p>
                </details>
                <div className="program-settings">
                  <label>
                    观察截止日
                    <input
                      type="date"
                      min={source.event_date}
                      value={state.asOf}
                      onChange={(e) => edit({ asOf: e.target.value })}
                    />
                  </label>
                  <label>
                    观察窗口（交易日）
                    <input
                      value={state.windows}
                      placeholder="多个天数用逗号分隔"
                      onChange={(e) => edit({ windows: e.target.value })}
                    />
                  </label>
                  <label>
                    基准指数或 ETF（可选）
                    <input
                      value={state.benchmark}
                      placeholder="000300.SH 或 ETF:510300.SH"
                      onChange={(e) => edit({ benchmark: e.target.value })}
                    />
                  </label>
                </div>
                <p>截止日留空时用最近已收盘交易日。从事件日到截止日最多 252 个交易日。</p>
                {issue && <p role="alert">{issue}</p>}
              </>
            )
          )}
          <div className="program-actions">
            <label>
              <input
                type="checkbox"
                disabled={!source}
                checked={sync}
                onChange={(e) => setSync(e.target.checked)}
              />
              本次联网补齐缺失行情
            </label>
            <Button
              disabled={!source || !!issue || busy}
              onClick={() => {
                if (!source || issue) return;
                run.mutate({
                  request: {
                    ...source,
                    as_of: state.asOf || null,
                    windows,
                    benchmark,
                  },
                  sync,
                });
              }}
            >
              <Play size={16} />
              {run.isPending ? "正在追踪" : "运行追踪"}
            </Button>
          </div>
          {sync && <p>会向配置的数据源按交易日请求缺失行情。</p>}
          {run.error && (
            <Notice error>
              {errorMessage(run.error)} <Link to="/data">检查数据来源</Link>
            </Notice>
          )}
        </fieldset>
      </div>
      {result && !busy && !run.error && (
        <div ref={output} className="program-output">
          <FollowResults result={result} />
        </div>
      )}
    </div>
  );
}
