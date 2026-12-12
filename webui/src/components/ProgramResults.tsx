import { ChevronLeft, ChevronRight, Download, Search, X } from "lucide-react";
import { useRef } from "react";
import { Link } from "react-router-dom";
import type { ProgramResult, ProgramRow, ResearchProgram } from "../api/client";
import { downloadJson } from "../lib/download";
import { number, percent } from "../lib/format";
import { conditionLabel, fieldValue, SAMPLE_LABELS } from "../lib/study";
import { pathLabels, ProgramPaths, RowPaths } from "./ProgramPaths";
import { Button, Empty, Notice } from "./ui";

export type ProgramView = {
  history: boolean;
  search: string;
  page: number;
  selected?: string;
};
const rowKey = (row: ProgramRow) => row.symbol + "-" + row.date;
const pageSize = 12;
function metricFor(program: ResearchProgram, key: string) {
  return program.metrics && Object.hasOwn(program.metrics, key) ? program.metrics[key] : null;
}

function reading(row: ProgramRow, key: string, program: ResearchProgram) {
  const value = row.values[key];
  if (value == null) return "未知";
  if (typeof value === "boolean") return value ? "成立" : "不成立";
  const metric = metricFor(program, key);
  return metric ? fieldValue(metric.field, value) : number(value, 4);
}

function Details({
  row,
  program,
  close,
}: {
  row: ProgramRow;
  program: ResearchProgram;
  close: () => void;
}) {
  const peers = Object.entries(row.peer_counts);
  return (
    <section className="program-proof" aria-label="逐股证据">
      <header>
        <h3>
          {row.name} · {row.date} 收盘 {number(row.close)}
        </h3>
        <Link to={`/stock/${row.symbol}?date=${row.date}`}>查看当日日线</Link>
        <button type="button" className="icon-button" aria-label="关闭逐股证据" onClick={close}>
          <X size={16} />
        </button>
      </header>
      <div>
        <section>
          <h3>分项数值</h3>
          <p>
            事件条件 · <code>{program.event}</code>
          </p>
          <dl>
            {Object.entries(row.values).map(([key, value]) => {
              const metric = metricFor(program, key);
              return (
                <div key={key}>
                  <dt>
                    {metric ? conditionLabel(metric) : key}
                    <small>{metric ? key : program.rules?.[key]}</small>
                  </dt>
                  <dd title={value == null ? "未知" : String(value)}>{reading(row, key, program)}</dd>
                </div>
              );
            })}
          </dl>
          {peers.length > 0 && (
            <p>参与比较的股票数 · {peers.map(([name, count]) => `${name} ${count} 只`).join(" · ")}</p>
          )}
        </section>
        <RowPaths row={row} options={program.paths} />
      </div>
    </section>
  );
}

export function ProgramResults({
  result,
  view,
  onView,
}: {
  result: ProgramResult;
  view?: ProgramView;
  onView: (value: ProgramView) => void;
}) {
  const { coverage, program } = result;
  const detail = useRef<HTMLDivElement>(null);
  const { history, page, selected, search } = view ?? {
    history: !result.current.length && result.events.length > 0,
    page: 0,
    selected: undefined,
    search: "",
  };
  const records = history ? result.events : result.current;
  const rows = records.filter(({ symbol, name, industry }) =>
    `${symbol} ${name} ${industry ?? ""}`.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const active = rows.find((row) => rowKey(row) === selected);
  const metrics = Object.entries(program.metrics ?? {}).slice(0, 3);
  const open = (key?: string) => {
    onView({ history, page, search, selected: key });
    if (key) requestAnimationFrame(() => detail.current?.scrollIntoView?.({ block: "nearest" }));
  };
  return (
    <section className="program-sheet program-results" aria-label="程序结果">
      <header>
        <h2>{program.title}</h2>
        <span>
          {result.first_date} 至 {result.as_of}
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
          <p>每只股票在一个交易日记一个股日</p>
        </section>
        <section>
          <h3>事件采样 · {SAMPLE_LABELS[program.sample_policy]}</h3>
          <strong>{number(coverage.events, 0)} 次</strong>
          <p>采样前共 {number(coverage.historical_matched, 0)} 个股日满足条件</p>
        </section>
      </div>
      <div role="group" aria-label="结果类型" className="program-tabs">
        <button
          type="button"
          aria-pressed={!history}
          onClick={() => onView({ history: false, page: 0, search: "" })}
        >
          截止日命中 <b>{coverage.matched}</b>
        </button>
        <button
          type="button"
          aria-pressed={history}
          onClick={() => onView({ history: true, page: 0, search: "" })}
        >
          历史事件 <b>{coverage.events}</b>
        </button>
      </div>
      {history && program.sample_policy === "first" && (
        <p>只采前一交易日明确未满足、当日满足的事件。截止日命中名单独立计算。</p>
      )}
      {history && <ProgramPaths result={result} />}
      {history && result.truncated && (
        <Notice>
          仅返回最近 {records.length} 条历史明细。汇总按全部 {coverage.events}{" "}
          次事件计算，下载结果也受明细条数限制。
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
              onChange={(e) => onView({ history, page: 0, search: e.target.value })}
            />
          </label>
          <span>共 {number(rows.length, 0)} 条 · 点击股票查看分项数值</span>
        </div>
      )}
      <div ref={detail}>
        {active && <Details key={rowKey(active)} row={active} program={program} close={() => open()} />}
      </div>
      {rows.length ? (
        <div className="table-scroll">
          <table aria-label={history ? "历史事件明细" : "截止日命中名单"}>
            <thead>
              <tr>
                <th>股票</th>
                {history && <th>事件日</th>}
                <th>收盘价</th>
                {metrics.map(([name, metric]) => (
                  <th key={name} title={name}>
                    {conditionLabel(metric)}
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
                        aria-label={`查看 ${row.name} ${row.date} 证据`}
                      >
                        <strong>{row.name}</strong>
                        <small>
                          {row.symbol} · {row.industry || "未分类"}
                        </small>
                      </button>
                    </td>
                    {history && <td>{row.date}</td>}
                    <td>{number(row.close)}</td>
                    {metrics.map(([name]) => (
                      <td key={name}>{reading(row, name, program)}</td>
                    ))}
                    {history &&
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
        <Empty
          title={
            search
              ? "没有匹配的明细"
              : history
                ? "暂无历史事件"
                : coverage.evaluated
                  ? "可判断的股票中没有命中"
                  : "当前没有可判断的股票"
          }
        >
          {!search && !coverage.evaluated && <Link to="/data">检查本机行情</Link>}
        </Empty>
      )}
      {rows.length > pageSize && (
        <div className="pagination">
          <Button
            variant="ghost"
            disabled={!page}
            onClick={() => onView({ history, search, page: page - 1 })}
          >
            <ChevronLeft size={16} />
            上一页
          </Button>
          {page + 1} / {Math.ceil(rows.length / pageSize)}
          <Button
            variant="ghost"
            disabled={(page + 1) * pageSize >= rows.length}
            onClick={() => onView({ history, search, page: page + 1 })}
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
