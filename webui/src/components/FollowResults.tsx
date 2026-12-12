import { ChevronLeft, ChevronRight, Download, Search, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { FollowResult } from "../api/client";
import { downloadJson } from "../lib/download";
import { number, percent } from "../lib/format";
import { pathLabels, points, ProgramPaths, RowPaths } from "./ProgramPaths";
import { Button } from "./ui";

const pageSize = 12;

export function FollowResults({ result }: { result: FollowResult }) {
  const { coverage, summaries, rows, event_date, as_of, benchmark } = result;
  const context = { paths: result, benchmark };
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [days, setDays] = useState(summaries[0]?.window);
  const [selected, setSelected] = useState<string>();
  const proof = useRef<HTMLDivElement>(null);
  const filtered = rows.filter(({ name, symbol, industry }) =>
    [name, symbol, industry].some((value) => value?.toLowerCase().includes(search.trim().toLowerCase())),
  );
  const active = filtered.find((row) => row.symbol === selected);
  const changePage = (index: number) => {
    setPage(index);
    setSelected(undefined);
  };
  return (
    <section className="program-sheet program-results" aria-label="原名单追踪结果">
      <header>
        <h2>原名单追踪</h2>
        <span>
          {event_date} 至 {as_of}{benchmark && ` · 基准 ${benchmark}`}
        </span>
        <Button
          variant="secondary"
          title="含全部原名单成员及路径"
          onClick={() => downloadJson(result, `follow-${event_date}-${as_of}.json`)}
        >
          <Download size={15} />
          下载结果
        </Button>
      </header>
      <p>
        事件日收盘可核对 {coverage.evaluated} / {coverage.total} 只，缺失 {coverage.missing}{" "}
        只。各窗口只统计有事件日收盘的成员。
      </p>
      <ProgramPaths program={context} summaries={summaries} />
      <h3>原成员明细</h3>
      <div className="program-find">
        <label className="search-field">
          <Search size={16} />
          <input
            aria-label="查找原成员"
            placeholder="股票名称、代码或行业"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              changePage(0);
            }}
          />
        </label>
        <select aria-label="明细观察窗口" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {summaries.map(({ window }) => (
            <option key={window} value={window}>
              后 {window} 日
            </option>
          ))}
        </select>
        <span>共 {filtered.length} 只 · 点击股票查看各窗口路径</span>
      </div>
      <div ref={proof}>
        {active && (
          <section className="program-proof" aria-label="原成员路径">
            <header>
              <h3>
                {active.name || active.symbol} · 事件日收盘 {number(active.close)}
              </h3>
              <Link to={`/stock/${active.symbol}?date=${event_date}`}>查看当日日线</Link>
              <button
                className="icon-button"
                aria-label="关闭原成员路径"
                onClick={() => setSelected(undefined)}
              >
                <X size={16} />
              </button>
            </header>
            {active.reason && <p>{active.reason}</p>}
            <RowPaths key={active.symbol} row={active} program={context} activeWindow={days} />
          </section>
        )}
      </div>
      {filtered.length > 0 ? (
        <div className="table-scroll">
          <table aria-label="原成员明细">
            <thead>
              <tr>
                <th>股票</th>
                <th>状态</th>
                <th>事件日收盘</th>
                <th>收盘涨跌</th>
                <th>次日开盘至期末</th>
                <th>最大收盘回撤</th>
                {benchmark && <th>较基准超额</th>}
              </tr>
            </thead>
            <tbody>
              {filtered.slice(page * pageSize, (page + 1) * pageSize).map((row) => {
                const path = row.paths.find((item) => item.window === days);
                const expanded = row.symbol === selected;
                return (
                  <tr
                    key={row.symbol}
                    className={expanded ? "selected" : ""}
                    onClick={() => {
                      setSelected(expanded ? undefined : row.symbol);
                      if (!expanded)
                        requestAnimationFrame(() =>
                          proof.current?.scrollIntoView?.({ block: "nearest" }),
                        );
                    }}
                  >
                    <td>
                      <button aria-expanded={expanded}>
                        <strong>{row.name || row.symbol}</strong>
                        {row.name && (
                          <small>
                            {row.symbol} · {row.industry || "未分类"}
                          </small>
                        )}
                      </button>
                    </td>
                    <td>{path ? pathLabels[path.status] : row.reason || "缺少行情"}</td>
                    <td>{number(row.close)}</td>
                    <td>{percent(path?.return_pct, 2)}</td>
                    <td>{percent(path?.next_open_return_pct, 2)}</td>
                    <td>{percent(path?.max_drawdown_pct, 2)}</td>
                    {benchmark && <td>{points(path?.excess_pct)}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p>没有匹配的原成员。</p>
      )}
      {filtered.length > pageSize && (
        <div className="pagination">
          <Button variant="ghost" disabled={!page} onClick={() => changePage(page - 1)}>
            <ChevronLeft size={16} />
            上一页
          </Button>
          {page + 1} / {Math.ceil(filtered.length / pageSize)}
          <Button
            variant="ghost"
            disabled={(page + 1) * pageSize >= filtered.length}
            onClick={() => changePage(page + 1)}
          >
            下一页
            <ChevronRight size={16} />
          </Button>
        </div>
      )}
      {result.warnings.map((warning) => (
        <p key={warning}>{warning}</p>
      ))}
    </section>
  );
}
