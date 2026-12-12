import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Download,
  Search,
} from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import type {
  ExperimentOutcome,
  ExperimentResult,
  ExperimentRow,
  TrendComparisonSnapshot,
} from "../api/client";
import { conditionText, fieldValue } from "../lib/study";
import { number } from "../lib/format";
import { Button, Empty, Notice } from "./ui";

const statusLabels = {
  entered: "新出现",
  continued: "持续",
  exited: "退出",
  unchanged: "均未命中",
  uncertain: "无法比较",
};
const outcomeLabel = (outcome: ExperimentOutcome) =>
  outcome.current.matched == null
    ? "资料不足"
    : outcome.current.matched
      ? "命中"
      : outcome.near_miss
        ? "差一项"
        : "未命中";

function Evidence({
  snapshot,
  day,
}: {
  snapshot: TrendComparisonSnapshot;
  day: string;
}) {
  return (
    <section>
      <h3>
        {day} · 收盘 {number(snapshot.close)}
      </h3>
      {snapshot.conditions?.map((check, i) => (
        <div key={i}>
          <span>{conditionText(check.condition)}</span>
          <b>
            {check.bound === "at_least" && "至少 "}
            {fieldValue(
              check.condition.field,
              check.actual,
              check.condition.value,
            )}
          </b>
          <span>
            {check.matched == null ? "未知" : check.matched ? "通过" : "未通过"}
          </span>
        </div>
      ))}
      {snapshot.matched == null && snapshot.reason && <p>{snapshot.reason}</p>}
    </section>
  );
}

function filtersFor(result: ExperimentResult) {
  const options: { label: string; check: (row: ExperimentRow) => boolean }[] = [
    {
      label: "任一组命中",
      check: (row) => row.outcomes.some((o) => o.current.matched),
    },
  ];
  if (result.variants.length > 1) {
    options.push({
      label: "共同命中",
      check: (row) => row.outcomes.every((o) => o.current.matched),
    });
    options.push({
      label: "各组有分歧",
      check: (row) =>
        row.outcomes.some((o) => o.current.matched) &&
        row.outcomes.some((o) => o.current.matched === false),
    });
  }
  options.push({
    label: "差一项",
    check: (row) => row.outcomes.some((o) => o.near_miss),
  });
  if (result.compared_at)
    for (const status of ["entered", "exited", "uncertain"] as const)
      options.push({
        label: statusLabels[status],
        check: (row) => row.outcomes.some((o) => o.status === status),
      });
  options.push({
    label: "资料不足",
    check: (row) => row.outcomes.some((o) => o.current.matched == null),
  });
  return options;
}

export function ExperimentResults({
  result,
  selectDate,
}: {
  result: ExperimentResult;
  selectDate: (date: string) => void;
}) {
  const noEvidence =
    result.scope_codes.length > 0 &&
    result.variants.every((item) => item.coverage.evaluated === 0);
  const filters = filtersFor(result);
  const [filter, setFilter] = useState(noEvidence ? filters.length - 1 : 0);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [detail, setDetail] = useState<{
    symbol: string;
    group: number;
  } | null>(null);
  const matching = result.rows.filter(filters[filter]!.check);
  const rows = matching.filter((row) =>
    [row.symbol, row.name, row.industry].some((value) =>
      value?.toLowerCase().includes(search.trim().toLowerCase()),
    ),
  );
  const groupCount = result.variants.length;
  const itemCount = 12;
  const hasScope = result.scope_codes.length > 0;
  const common = result.common_data_date;
  const pinned = {
    ...result.query,
    universe: "codes",
    codes: result.scope_codes,
    industries: [],
    boards: [],
    as_of: result.as_of,
    compare_to: result.compared_at,
  };
  return (
    <section className="experiment-results">
      <div className="experiment-result-header">
        <h2>
          {result.as_of} · {number(result.scope_codes.length, 0)} 只股票
        </h2>
        <span>
          {result.compared_at && "对照 " + result.compared_at + " · "}任一组命中{" "}
          {result.union_codes.length} 只
          {groupCount > 1 &&
            ` · 共同命中 ${result.intersection_codes.length} 只`}
          {result.excluded_st > 0 &&
            " · 已排除 " + result.excluded_st + " 只 ST 或退市标记"}
        </span>
      </div>
      {common && common !== result.as_of && (
        <Notice>
          本地有 {result.common_data_count} 只的日线截至 {common}。
          <Button variant="secondary" onClick={() => selectDate(common)}>
            改用该日期
          </Button>
        </Notice>
      )}
      {noEvidence && (
        <Notice>
          所有组都缺少足够的日线，暂时无法判断哪些股票满足条件。{" "}
          <Link className="discovery-text-link" to="/data">
            准备行情
          </Link>
        </Notice>
      )}
      {!hasScope && (
        <Notice>当前范围没有股票。请核对股票池、行业和排除项。</Notice>
      )}
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>条件组</th>
              <th>命中 / 可核对</th>
              <th>差一项</th>
              <th>资料不足</th>
              {result.compared_at && (
                <>
                  <th>新出现</th>
                  <th>持续</th>
                  <th>退出</th>
                  <th>无法比较</th>
                </>
              )}
              <th>核对条件</th>
            </tr>
          </thead>
          <tbody>
            {result.variants.map((variant, i) => {
              const conditions = result.query.variants[i]!.conditions;
              return (
                <tr key={variant.name}>
                  <td>
                    <strong>{variant.name}</strong>
                    <small>{conditions.map(conditionText).join(" 且 ")}</small>
                  </td>
                  <td>
                    {variant.coverage.matched} / {variant.coverage.evaluated}
                  </td>
                  <td>{variant.near_miss}</td>
                  <td>{variant.coverage.missing}</td>
                  {variant.comparison && (
                    <>
                      <td>{variant.comparison.entered}</td>
                      <td>{variant.comparison.continued}</td>
                      <td>{variant.comparison.exited}</td>
                      <td>{variant.comparison.uncertain}</td>
                    </>
                  )}
                  <td>
                    {hasScope && (
                      <Link
                        to="/studies/new"
                        state={{
                          query: {
                            title: variant.name,
                            universe: "codes",
                            codes: result.scope_codes,
                            as_of: result.as_of,
                            conditions,
                            reference: null,
                            swing_reversal_pct: result.query.swing_reversal_pct,
                            lookback_days: 120,
                            forward_days: 5,
                            sample_policy: "first",
                          },
                        }}
                      >
                        核对历史
                      </Link>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p>
        差一项指该组至少有两个条件、每项均可核对且只有一项未通过。历史核对按本次完整范围研究价格。
        {result.query.exclude_st && "不核验历史 ST 身份。"}
        点击下表的结果，查看每项的实际值。
      </p>
      <div className="experiment-tabs" role="group" aria-label="结果分组">
        {filters.map(({ label, check }, i) => (
          <button
            key={label}
            aria-pressed={i === filter}
            onClick={() => {
              setFilter(i);
              setDetail(null);
              setPage(0);
              setSearch("");
            }}
          >
            {label} <small>{result.rows.filter(check).length}</small>
          </button>
        ))}
      </div>
      <div className="experiment-actions">
        <label className="search-field">
          <Search size={16} />
          <input
            aria-label="查找对照股票"
            placeholder="名称、代码或行业"
            value={search}
            onChange={(e) => {
              setPage(0);
              setDetail(null);
              setSearch(e.target.value);
            }}
          />
        </label>
        {rows.length > 0 && (
          <Link
            to="/"
            state={{
              discoveryQuery: {
                universe: "codes",
                codes: rows.map((row) => row.symbol),
                industries: [],
                window: 20,
                as_of: result.as_of,
              },
            }}
          >
            观察这 {rows.length} 只股票 <ArrowRight size={15} />
          </Link>
        )}
      </div>
      {rows.length > 0 ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>股票</th>
                {result.variants.map((v) => (
                  <th key={v.name}>{v.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows
                .slice(page * itemCount, (page + 1) * itemCount)
                .map((row) => {
                  const selected =
                    detail?.symbol === row.symbol
                      ? row.outcomes[detail.group]
                      : null;
                  return (
                    <Fragment key={row.symbol}>
                      <tr>
                        <td>
                          <Link
                            to={`/stock/${row.symbol}?date=${result.as_of}`}
                          >
                            {row.name}
                          </Link>
                          <small>
                            {row.symbol} {row.industry}
                          </small>
                        </td>
                        {row.outcomes.map((outcome, i) => (
                          <td key={outcome.name}>
                            <button
                              type="button"
                              aria-label={`${row.name} · ${outcome.name} · ${outcomeLabel(outcome)}`}
                              aria-expanded={selected === outcome}
                              onClick={() =>
                                setDetail(
                                  selected === outcome
                                    ? null
                                    : { symbol: row.symbol, group: i },
                                )
                              }
                            >
                              <span
                                className={
                                  outcome.current.matched
                                    ? "experiment-hit"
                                    : ""
                                }
                              >
                                {outcomeLabel(outcome)}
                              </span>
                              {outcome.status && (
                                <small>{statusLabels[outcome.status]}</small>
                              )}
                            </button>
                          </td>
                        ))}
                      </tr>
                      {selected && (
                        <tr>
                          <td
                            colSpan={groupCount + 1}
                            className="experiment-breakdown"
                          >
                            <h3>
                              {row.name} · {selected.name}
                            </h3>
                            <div>
                              <Evidence
                                snapshot={selected.current}
                                day={result.as_of}
                              />
                              {selected.previous && result.compared_at && (
                                <Evidence
                                  snapshot={selected.previous}
                                  day={result.compared_at}
                                />
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title={search ? "没有符合搜索的股票" : "这个分组没有股票"}>
          <p>切换分组或修改条件后重新运行。</p>
        </Empty>
      )}
      {rows.length > itemCount && (
        <div className="pagination">
          <Button
            aria-label="上一页"
            variant="ghost"
            disabled={!page}
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft size={15} />
          </Button>
          {page + 1} / {Math.ceil(rows.length / itemCount)}
          <Button
            aria-label="下一页"
            variant="ghost"
            disabled={(page + 1) * itemCount >= rows.length}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={15} />
          </Button>
        </div>
      )}
      {hasScope && (
        <details className="experiment-export">
          <summary>固定日期和全部成员，交给 AI 复查</summary>
          <p>
            文件包含 {result.scope_codes.length}{" "}
            只原范围股票的代码和各组条件。会按固定名单重新读取本地行情，后续数据修订可能改变结果。
            {result.query.exclude_st && "排除项仍按运行时的上市简称复核。"}
          </p>
          <a
            className="button button--secondary"
            download="replay.json"
            href={
              "data:application/json;charset=utf-8," +
              encodeURIComponent(JSON.stringify(pinned))
            }
          >
            <Download size={15} />
            下载复查文件
          </a>
          <code>kan experiment replay.json</code>
        </details>
      )}
      {result.warnings.map((warning) => (
        <p key={warning}>{warning}</p>
      ))}
    </section>
  );
}
