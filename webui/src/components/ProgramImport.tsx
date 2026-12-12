import { useQuery } from "@tanstack/react-query";
import { ChevronRight, ClipboardPaste, FolderOpen, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, type ProgramResult, type ResearchProgram } from "../api/client";
import { errorMessage, number } from "../lib/format";
import { Button, Loading, Notice } from "./ui";

export type Incoming = {
  kind: "local" | "file" | "definition" | "trend";
  program: ResearchProgram;
  result?: ProgramResult;
};
export const importNames = {
  local: ["本机研究", "载入本机结果"],
  file: ["外部结果文件", "载入文件结果"],
  definition: ["外部程序", "载入程序"],
  trend: ["从趋势筛选带入", "载入筛选条件"],
} as const;
export type ProgramSource = File | string | { localId: string };

export function parseProgram(text: string): unknown {
  // AI 常将单份 JSON 包在代码围栏中。只接受整段，不从解释文字中猜测可用片段。
  const raw = text.trim();
  const block = /^```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```$/i.exec(raw);
  try {
    return JSON.parse(block?.[1] ?? raw);
  } catch {
    throw new Error("JSON 格式有误，请检查括号、引号和逗号。只需提供一份程序或完整结果。");
  }
}

export async function readProgramFile(input: ProgramSource): Promise<Incoming> {
  if (typeof input === "object" && "localId" in input) {
    const result = await api.localProgram(input.localId);
    return { kind: "local", program: result.program, result };
  }
  const size = typeof input === "string" ? new Blob([input]).size : input.size;
  if (size > 64 * 1024 * 1024)
    throw new Error("内容超过 64 MiB。请在命令行缩小明细范围后重新导出完整结果。");
  const data = parseProgram(typeof input === "string" ? input : await input.text());
  if (!data || typeof data !== "object" || Array.isArray(data))
    throw new Error("需要一份研究程序或完整结果 JSON。");
  if ("coverage" in data) {
    if (!("program" in data && "current" in data && "events" in data))
      throw new Error(
        "精简输出或单项报告没有完整明细。请导入原程序，或使用 kan program 的 --save-run 保存完整结果。",
      );
    const result = await api.replayProgram(data);
    return { kind: "file", program: result.program, result };
  }
  if (size > 4 * 1024 * 1024)
    throw new Error("程序文件超过 4 MiB。请精简自带数据，或在命令行运行后导入完整结果。");
  const definition = "valid" in data && data.valid === true && "program" in data ? data.program : data;
  return { kind: "definition", program: await api.validateProgram(definition) };
}

export function ProgramImport({
  busy,
  loading,
  read,
  panel,
  toggle,
}: {
  busy: boolean;
  loading: boolean;
  read: (file: File) => void;
  panel?: "paste" | "local";
  toggle: (name: "paste" | "local") => void;
}) {
  const file = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button
        variant="secondary"
        disabled={busy}
        aria-expanded={panel === "local"}
        onClick={() => toggle("local")}
      >
        <FolderOpen size={16} />
        本机研究
      </Button>
      <input
        type="file"
        accept=".json,application/json"
        hidden
        disabled={busy}
        aria-label="选择程序或完整结果"
        ref={file}
        onChange={(e) => {
          const selected = e.target.files?.[0];
          e.target.value = "";
          if (selected) read(selected);
        }}
      />
      <Button variant="secondary" disabled={busy} onClick={() => file.current?.click()}>
        <Upload size={15} />
        {loading && !panel ? "读取中" : "导入 JSON"}
      </Button>
      <Button
        variant="secondary"
        disabled={busy}
        aria-expanded={panel === "paste"}
        onClick={() => toggle("paste")}
      >
        <ClipboardPaste size={15} />
        粘贴 JSON
      </Button>
    </>
  );
}

export function LocalPrograms({
  busy,
  read,
  close,
}: {
  busy: boolean;
  read: (input: ProgramSource) => void;
  close: () => void;
}) {
  // 仅在用户主动打开时读取。关闭面板即释放列表，不后台轮询或自动载入完整记录。
  const files = useQuery({
    queryKey: ["program-local-list"],
    queryFn: api.localPrograms,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const records = files.data ?? [];
  return (
    <section className="program-sheet program-local" aria-label="本机研究列表">
      <header>
        <h2>本机研究</h2>
        <Button variant="ghost" disabled={busy || files.isFetching} onClick={() => void files.refetch()}>
          刷新列表
        </Button>
        <Button variant="ghost" disabled={busy} onClick={close}>
          收起
        </Button>
      </header>
      <p>这里仅列出主动留给本机网页的研究。打开可查看已保存的名单和明细，不会联网或重新计算。</p>
      {files.isLoading && <Loading>正在读取本机记录</Loading>}
      {busy && <Loading>正在载入研究结果</Loading>}
      {files.error && <Notice error>{errorMessage(files.error)}</Notice>}
      {!files.isLoading && !files.error && records.length === 0 && (
        <p className="program-local-help">
          暂无记录。可让 AI 用 <code>kan_replay</code> 的 <code>send_to_web</code> 留下结果， 或在命令行使用{" "}
          <code>--to-web</code>，然后刷新列表。
        </p>
      )}
      <div className="program-local-files">
        {records.map((item) => (
          <button type="button" key={item.id} disabled={busy} onClick={() => read({ localId: item.id })}>
            <span>
              <strong>{item.title}</strong>
              <small>
                <time dateTime={item.saved_at}>
                  {new Date(item.saved_at).toLocaleString("zh-CN", {
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}
                </time>{" "}
                保存{item.engine_version && ` · kan ${item.engine_version}`}
              </small>
              <small className="program-local-id">
                编号 <code>{item.id}</code>
              </small>
            </span>
            <span>
              截止 {item.as_of}
              <small>
                命中 {number(item.matched, 0)} 只 · 入样 {number(item.events, 0)} 次
              </small>
            </span>
            <ChevronRight size={16} aria-hidden="true" />
          </button>
        ))}
      </div>
    </section>
  );
}

export function ProgramPaste({
  busy,
  read,
  cancel,
}: {
  busy: boolean;
  read: (text: string) => void;
  cancel: () => void;
}) {
  const [text, setText] = useState("");
  return (
    <section className="program-sheet program-paste" aria-label="粘贴 JSON">
      <label>
        粘贴程序或完整结果
        <textarea
          autoFocus
          spellCheck={false}
          disabled={busy}
          rows={6}
          value={text}
          placeholder="支持 AI 返回的一份 JSON 或 JSON 代码块"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <div className="button-row">
        <p>只在本机校验，读取内容不会运行程序。</p>
        <Button variant="ghost" disabled={busy} onClick={cancel}>
          取消粘贴
        </Button>
        <Button disabled={busy || !text.trim()} onClick={() => read(text)}>
          读取内容
        </Button>
      </div>
    </section>
  );
}
