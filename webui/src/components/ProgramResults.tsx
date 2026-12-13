import { ChevronLeft, ChevronRight, Download, Search, X } from "lucide-react";
import { useRef } from "react";
import { Link } from "react-router-dom";
import type { ProgramResult, ProgramRow, ResearchProgram } from "../api/client";
import { downloadJson } from "../lib/download";
import { number, percent } from "../lib/format";
import { inputLabel, ProgramReadings, reading } from "./ProgramReadings";
import { conditionLabel, SAMPLE_LABELS } from "../lib/study";
import { pathLabels, ProgramPaths, RowPaths } from "./ProgramPaths";
import { ProgramReport } from "./ProgramReport";
import { AuditResults } from "./ProgramAudit";
import { ProfileResults } from "./ProgramProfiles";
import { FactorResults } from "./ProgramFactors";
import { SimilarResults } from "./ProgramSimilar";
import { SegmentResults } from "./ProgramSegments";
import { researchTabs } from "./ProgramResearch";
import { ProgramTimeline, type TimelineView } from "./ProgramTimeline";
import type { TimelineFollow } from "../lib/follow";
import { ExecutionEvidence, ExecutionReport } from "./ProgramExecution";
import { ProgramMarket } from "./ProgramMarket";
import { ProgramTrials, parameters } from "./ProgramTrials";
import "../styles/program-dimension-results.css";
import { Button, Empty, Notice } from "./ui";

export type ProgramView = {
  tab: "current" | "history" | "timeline" | "analysis" | "checks" | "sweep" | "market" | "execution" | typeof researchTabs[number][0];
  search: string;
  page: number;
  selected?: string;
  timeline?: TimelineView;
};
type Check = NonNullable<ProgramResult["analysis"]>["explanations"][number];
type Row = ProgramRow | Check;
const rowKey = (row: Row) => ("date" in row ? row.symbol + "-" + row.date : row.symbol);
function status(row: Check) {
  if (!row.in_scope) return "范围外";
  if (row.matched == null) return "未知";
  return row.matched ? "命中" : "未命中";
}
const pageSize = 12;
function Details({
  row,
  program,
  date,
  close,
}: {
  row: Row;
  date: string;
  program: ResearchProgram;
  close: () => void;
}) {
  const peers = Object.entries(row.peer_counts ?? {});
  return (
    <section className="program-proof" aria-label="逐股证据">
      <header>
        <h3>
          {row.name || row.symbol} · {date} 收盘 {number(row.close)}
        </h3>
        <Link to={`/stock/${row.symbol}?date=${date}`}>查看当日日线</Link>
        <button type="button" className="icon-button" aria-label="关闭逐股证据" onClick={close}>
          <X size={16} />
        </button>
      </header>
      <div>
        <section>
          <h3>分项数值</h3>
          {"matched" in row && (
            <p>
              {status(row)}
              {row.reason && ` · ${row.reason}`}
            </p>
          )}
          <p>
            事件条件 · <code>{program.event}</code>
          </p>
          <ProgramReadings row={row} program={program} />
          {peers.length > 0 && (
            <p>参与比较的股票数 · {peers.map(([name, count]) => `${name} ${count} 只`).join(" · ")}</p>
          )}
        </section>
        {"paths" in row && <RowPaths row={row} program={program} />}
      </div>
      {"execution" in row && <ExecutionEvidence rows={row.execution} />}
    </section>
  );
}

export function ProgramResults({
  result,
  view,
  onView,
  onFollow,
}: {
  result: ProgramResult;
  view?: ProgramView;
  onView: (value: ProgramView) => void;
  onFollow?: TimelineFollow;
}) {
  const { coverage, program, analysis } = result;
  const detail = useRef<HTMLDivElement>(null);
  const only = program.analysis?.only;
  const research = researchTabs.filter(([key]) => analysis?.[key]);
  const fallback = only && analysis?.timeline?.length ? "timeline" :
    only && analysis?.explanations.length ? "checks" :
    !only && !result.current.length && coverage.events > 0 ? "history" : "current";
  const { tab, page, selected, search }: ProgramView = view ?? {
    tab: research[0]?.[0] ?? fallback,
    page: 0,
    search: "",
  };
  const history = tab === "history";
  const checks = analysis?.explanations ?? [];
  const hasReport =
    analysis &&
    (analysis.comparisons.length || program.analysis?.breakdown || program.analysis?.common_windows);
  const records: Row[] = history
    ? result.events
    : tab === "checks"
      ? checks
      : tab === "current"
        ? result.current
        : [];
  const dates = program.analysis?.sample_dates;
  const rows = records.filter(({ symbol, name, industry }) =>
    `${symbol} ${name} ${industry ?? ""}`.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const active = rows.find((row) => rowKey(row) === selected);
  const metrics = Object.entries(program.metrics ?? {}).slice(0, 3);
  const aliases = [...Object.keys(program.inputs ?? {}), ...Object.keys(program.market ?? {})].slice(0, 3);
  const additionalTabs: [ProgramView["tab"], string][] = research.map(([key, title]) => [key, title]);
  if (analysis?.timeline?.length) additionalTabs.push(["timeline", "逐日变化"]);
  if (result.sweep) additionalTabs.push(["sweep", `参数实验 ${result.sweep.trials.length}`]);
  if (result.market?.length || Object.keys(result.scope_daily ?? {}).length) {
    additionalTabs.push(["market", "市场与范围"]);
  }
  if (result.execution?.length) additionalTabs.push(["execution", "成交模拟"]);
  const open = (key?: string) => {
    onView({ tab, page, search, selected: key });
    if (key) requestAnimationFrame(() => detail.current?.scrollIntoView?.({ block: "nearest" }));
  };
  return (
    <section className="program-sheet program-results" aria-label="程序结果">
      <header>
        <h2>{program.title}</h2>
        <span>
          {result.first_date} 至 {result.as_of}{program.benchmark && ` · 基准 ${program.benchmark}`}
          {program.note && ` · 实验版本 ${program.note.revision}`}
          {result.engine_version && ` · kan ${result.engine_version}`}
        </span>
        <Button
          variant="secondary"
          title="包含原范围代码、汇总和返回的全部明细"
          onClick={() => downloadJson(result, `program-result-${result.as_of}.json`)}
        >
          <Download size={15} />
          下载结果
        </Button>
      </header>
      {program.note && <div>
        <p>研究问题 · {program.note.question}</p>
        {program.note.counterevidence && <p>反证条件 · {program.note.counterevidence}</p>}
      </div>}
      <div className="program-coverage">
        <section>
          <h3>截止日覆盖</h3>
          <strong>
            {number(coverage.evaluated, 0)} / {number(coverage.total, 0)} 只
          </strong>
          <p>
            可核对 · 缺口 {number(coverage.missing, 0)} 只
            {coverage.excluded_st > 0 && ` · 已排除 ${coverage.excluded_st} 只 ST 或退市标记`}
          </p>
        </section>
        <section>
          <h3>历史覆盖</h3>
          <strong>
            {number(coverage.historical_evaluated, 0)} / {number(coverage.historical_total, 0)} 股日
          </strong>
          <p>条件可判 / 范围内股日{coverage.historical_quoted != null && ` · 有行情 ${number(coverage.historical_quoted, 0)} 股日`}</p>
        </section>
        <section>
          <h3>事件采样 · {SAMPLE_LABELS[program.sample_policy]}</h3>
          <strong>{number(coverage.events, 0)} 次</strong>
          <p>采样前共 {number(coverage.historical_matched, 0)} 个股日满足条件</p>
        </section>
      </div>
      {result.summaries.map(row => {
        const trade = result.execution?.find(t => t.window === row.window);
        return <p key={row.window}>{row.window} 日价格路径完整 {row.complete} / {row.total} · 未到期 {row.pending} · 缺行情 {row.missing}
          {trade && <>　模拟完整 {trade.complete} · 受阻 {trade.blocked} · 缺证据 {trade.missing} · 未到期 {trade.pending}</>}
        </p>;
      })}
      {!!result.chip_observations?.length && <details className="program-dates">
        <summary>筹码估计 · {result.chip_observations.length} 个观测日 · 展开核对可见日与有效数</summary>
        {result.chip_observations.map(row => <p key={row.date}>
          {row.date} 盘后 → {row.available_date} 可见 · {row.source} {row.status} · 返回 {row.rows} 条
          {!!row.revised_rows && <strong> · 同日截面修订 {row.revised_rows} 只</strong>}
          {row.snapshot_sha256 && <small title={row.snapshot_sha256}> · 版本 {row.snapshot_sha256.slice(0, 10)}</small>}
          {Object.entries(row.valid ?? {}).map(([name, n]) => ` · ${name} 有效 ${n} 只`)}
          {Object.entries(row.detail_issues ?? {}).map(([symbol, issue]) => ` · ${symbol} 明细 ${issue}`)}
        </p>)}
      </details>}
      {dates && dates.length > 0 && (
        <details className="program-dates">
          <summary>限定 {dates.length} 个历史入样日期</summary>
          <p>{dates.join("、")}</p>
        </details>
      )}
      {result.sweep?.trials[0] && (
        <p className="program-baseline">
          名单、历史事件与分组使用第 1 组参数 · {parameters(result.sweep.trials[0].parameters)}
        </p>
      )}
      <div role="group" aria-label="结果类型" className="program-tabs">
        <button
          type="button"
          aria-pressed={tab === "current"}
          onClick={() => onView({ tab: "current", page: 0, search: "" })}
        >
          截止日命中 <b>{coverage.matched}</b>
        </button>
        {!only && <button
          type="button"
          aria-pressed={history}
          onClick={() => onView({ tab: "history", page: 0, search: "" })}
        >
          历史事件 <b>{coverage.events}</b>
        </button>}
        {hasReport && (
          <button
            type="button"
            aria-pressed={tab === "analysis"}
            onClick={() => onView({ tab: "analysis", page: 0, search: "" })}
          >
            对照分析
          </button>
        )}
        {additionalTabs.map(([value, label]) => (
          <button
            type="button" key={value} aria-pressed={tab === value}
            onClick={() => onView({ tab: value, page: 0, search: "" })}
          >
            {label}
          </button>
        ))}
        {checks.length > 0 && (
          <button
            type="button"
            aria-pressed={tab === "checks"}
            onClick={() => onView({ tab: "checks", page: 0, search: "" })}
          >
            逐股核查 <b>{checks.length}</b>
          </button>
        )}
      </div>
      {tab === "analysis" && analysis && <ProgramReport result={result} report={analysis} />}
      {tab === "audit" && analysis?.audit && <AuditResults report={analysis.audit} program={program} />}
      {tab === "profiles" && analysis?.profiles && <ProfileResults report={analysis.profiles} program={program} />}
      {tab === "factors" && analysis?.factors && <FactorResults report={analysis.factors} program={program} />}
      {tab === "similar" && analysis?.similar && <SimilarResults report={analysis.similar} />}
      {tab === "segments" && analysis?.segments && <SegmentResults report={analysis.segments} />}
      {tab === "timeline" && analysis?.timeline && (
        <ProgramTimeline
          days={analysis.timeline}
          names={analysis.timeline_names}
          historical={Boolean(program.historical_scope)}
          view={view?.timeline}
          onView={(timeline) => onView({ tab, page, search, timeline })}
          onFollow={onFollow}
        />
      )}
      {tab === "sweep" && result.sweep && (
        <ProgramTrials sweep={result.sweep} simulated={Boolean(program.execution)} />
      )}
      {tab === "market" && <ProgramMarket result={result} />}
      {tab === "execution" && (
        <>
          <ExecutionReport rows={result.execution} options={program.execution} />
          <p>在「历史事件」中点击股票，可以核对每次模拟的价格、费用和受阻原因。</p>
        </>
      )}
      {history && program.sample_policy === "first" && (
        <p>只采前一交易日明确未满足、当日满足的事件。截止日命中名单独立计算。</p>
      )}
      {history && <ProgramPaths program={program} summaries={result.summaries} />}
      {history && (result.truncated || program.detail_offset > 0) && (
        <Notice>
          {program.detail_offset > 0
            ? `已跳过 ${Math.min(coverage.events, program.detail_offset)} 条，返回 ${records.length} 条历史明细。`
            : `仅返回最近 ${records.length} 条历史明细。`}
          汇总按全部 {coverage.events} 次事件计算，下载结果也受明细条数限制。
        </Notice>
      )}
      {records.length > 0 && (
        <div className="program-find">
          <label className="search-field">
            <Search size={16} />
            <input
              aria-label="查找结果"
              value={search}
              placeholder="股票名称、代码或行业"
              onChange={(e) => onView({ tab, page: 0, search: e.target.value })}
            />
          </label>
          <span>共 {number(rows.length, 0)} 条 · 点击股票查看分项数值</span>
        </div>
      )}
      <div ref={detail}>
        {active && (
          <Details
            key={rowKey(active)}
            row={active}
            date={"date" in active ? active.date : result.as_of}
            program={program}
            close={() => open()}
          />
        )}
      </div>
      {rows.length ? (
        <div className="table-scroll">
          <table
            aria-label={history ? "历史事件明细" : tab === "checks" ? "截止日逐股核查" : "截止日命中名单"}
          >
            <thead>
              <tr>
                <th>股票</th>
                {tab === "checks" && <th>判断与原因</th>}
                {history && <th>事件日</th>}
                <th>收盘价</th>
                {metrics.map(([name, metric]) => (
                  <th key={name} title={name}>
                    {conditionLabel(metric)}
                  </th>
                ))}
                {aliases.map((name) => (
                  <th key={name} className="program-results-alias">
                    {name}
                    <small>{inputLabel(program, name)}</small>
                  </th>
                ))}
                {history &&
                  result.summaries.map(({ window }) => <th key={window}>后 {window} 日涨跌</th>)}
              </tr>
            </thead>
            <tbody>
              {rows.slice(page * pageSize, (page + 1) * pageSize).map((row) => {
                const key = rowKey(row);
                const expanded = selected === key;
                return (
                  <tr
                    key={key}
                    className={expanded ? "selected" : ""}
                    onClick={() => open(expanded ? undefined : key)}
                  >
                    <td>
                      <button
                        type="button"
                        aria-expanded={expanded}
                        aria-label={`查看 ${row.name || row.symbol} ${"date" in row ? row.date : result.as_of} 证据`}
                      >
                        <strong>{row.name || row.symbol}</strong>
                        <small>
                          {row.symbol} · {row.industry || "未分类"}
                        </small>
                      </button>
                    </td>
                    {"matched" in row && (
                      <td>
                        {status(row)}
                        {row.reason && <small className="program-reason">{row.reason}</small>}
                      </td>
                    )}
                    {history && "date" in row && <td>{row.date}</td>}
                    <td>{number(row.close)}</td>
                    {metrics.map(([name]) => (
                      <td key={name}>{reading(row, name, program)}</td>
                    ))}
                    {aliases.map((name) => <td key={name}>{reading(row, name, program)}</td>)}
                    {history &&
                      "paths" in row &&
                      result.summaries.map(({ window }) => {
                        const path = row.paths.find((item) => item.window === window);
                        return (
                          <td key={window}>
                            {!path
                              ? "未知"
                              : path.status === "complete"
                                ? percent(path.return_pct, 2)
                                : pathLabels[path.status]}
                          </td>
                        );
                      })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        (history || tab === "current" || tab === "checks") && (
          <Empty
            title={
              search
                ? "没有匹配的明细"
                : history
                  ? coverage.events
                    ? "已跳过全部明细，请调小跳过条数并重新运行"
                    : "暂无历史事件"
                  : coverage.evaluated
                    ? "可判断的股票中没有命中"
                    : "当前没有可判断的股票"
            }
          >
            {!search && !coverage.evaluated && <Link to="/data">检查本机行情</Link>}
          </Empty>
        )
      )}
      {rows.length > pageSize && (
        <div className="pagination">
          <Button
            variant="ghost"
            disabled={!page}
            onClick={() => onView({ tab, search, page: page - 1 })}
          >
            <ChevronLeft size={16} />
            上一页
          </Button>
          {page + 1} / {Math.ceil(rows.length / pageSize)}
          <Button
            variant="ghost"
            disabled={(page + 1) * pageSize >= rows.length}
            onClick={() => onView({ tab, search, page: page + 1 })}
          >
            下一页
            <ChevronRight size={16} />
          </Button>
        </div>
      )}
      {result.warnings.map((warning, index) => (
        <p key={index}>{warning}</p>
      ))}
    </section>
  );
}
