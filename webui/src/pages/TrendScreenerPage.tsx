import {
  hashKey,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Download,
  ChevronLeft,
  ChevronRight,
  List,
  ChartScatter,
  Search,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  api,
  type TrendSearchQuery,
  type TrendSearchRow,
} from "../api/client";
import {
  ComparisonSummary,
  TrendChangesTable,
  type ChangeFilter,
} from "../components/TrendComparison";
import { TrendFilters } from "../components/TrendFilters";
import {
  TrendMatches,
  orderedMatches,
  type RowOrder,
} from "../components/TrendMatches";
import { TrendStockDetail } from "../components/TrendStockDetail";
import "../styles/trend-workspace.css";
import {
  TrendScatter,
  type MapBounds,
  type TrendPoint,
} from "../components/TrendScatter";
import { Button, Empty, Loading, Notice } from "../components/ui";
import {
  conditionText,
  MAX_METRICS,
  metricKey,
  UNIVERSE_LABELS,
} from "../lib/study";
import {
  blankScreenDraft,
  BOARD_LABELS,
  historicalQuery,
  screenDraftToQuery,
  screenInputError,
  screenQueryToDraft,
  type ScreenerDraft,
} from "../lib/screener";
import { errorMessage, number } from "../lib/format";
import { downloadJson } from "../lib/download";

const storageKey = "manmankan.trend-screen";
type PreviousScreen = {
  draft: ScreenerDraft;
  submitted: TrendSearchQuery | null;
  imported: boolean;
  asOf: string;
  count: number;
};
async function readTrendResult(file: File) {
  if (file.size > 64 * 1024 * 1024)
    throw new Error("文件超过 64 MiB，可用 kan trend --summary 导出精简结果。");
  let value: unknown;
  try {
    value = JSON.parse(await file.text());
  } catch {
    throw new Error("无法读取 JSON，请选择网页或 kan trend 导出的筛选结果。");
  }
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error(
      "需要完整筛选结果或 --summary JSON，不能直接导入代码列表。",
    );
  return api.recheckTrend(value);
}

function remembered(): {
  draft: ScreenerDraft;
  submitted: TrendSearchQuery | null;
  previous: PreviousScreen[];
} {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (
      saved?.draft &&
      Array.isArray(saved.draft.conditions) &&
      typeof saved.draft.industries === "string"
    )
      return {
        draft: { ...blankScreenDraft(), ...saved.draft },
        submitted: saved.submitted,
        previous: saved.previous ?? [],
      };
  } catch {
    /* 没有有效草稿时从空白问题开始。 */
  }
  return { draft: blankScreenDraft(), submitted: null, previous: [] };
}
function summary(query: TrendSearchQuery) {
  if (query.conditions?.length)
    return query.conditions.map(conditionText).join(" · ");
  return "浏览当前股票池";
}

function TrendProgramActions({ source, asOf, disabled }: {
  source: TrendSearchQuery; asOf: string; disabled: boolean;
}) {
  const navigate = useNavigate();
  const convert = useMutation({ mutationFn: api.trendProgram });
  function open(mode: "screen" | "audit") {
    // 带入原范围与实际截止日，避免把界面搜索、分页或本次命中名单误当成基础范围。
    convert.mutate({ source: { ...source, as_of: asOf }, mode, lookback_days: 1 }, {
      onSuccess: trendProgram => void navigate("/studies/program", { state: { trendProgram } }),
    });
  }
  return <>
    <div className="screen-history-action">
      <Button variant="secondary" disabled={disabled || convert.isPending} onClick={() => open("screen")}>
        转为研究程序 <ArrowRight size={14} />
      </Button>
      <Button variant="secondary" disabled={disabled || convert.isPending} onClick={() => open("audit")}>
        核对条件贡献 <ArrowRight size={14} />
      </Button>
      <p>带入原范围和 {asOf} 的筛选条件，可先编辑再运行。{source.compare_to && "不带入两日名单变化。"}</p>
    </div>
    {!disabled && convert.error && <Notice error>{errorMessage(convert.error)}</Notice>}
  </>;
}

export function TrendScreenerPage() {
  const navigate = useNavigate(),
    client = useQueryClient();
  const location = useLocation();
  const [initial] = useState(() => {
    const query = location.state?.discoveryQuery as
      | TrendSearchQuery
      | undefined;
    return query
      ? {
          draft: screenQueryToDraft(query, Boolean(query.conditions?.length)),
          submitted: query,
          previous: [],
        }
      : remembered();
  });
  const [draft, setDraft] = useState(initial.draft);
  const [previous, setPrevious] = useState(initial.previous);
  const parent = previous.at(-1);
  const [submitted, setSubmitted] = useState<TrendSearchQuery | null>(
    initial.submitted,
  );
  const [order, setOrder] = useState<RowOrder>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  const resultsRef = useRef<HTMLElement>(null);
  const scrollOnResult = useRef(false);
  const [search, setSearch] = useState("");
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const explicitSelection = useRef<string | null>(null);
  const [view, setView] = useState<"table" | "map">("table");
  const [listMode, setListMode] = useState<"matches" | "missing" | "changes">(
    "matches",
  );
  const [changeFilter, setChangeFilter] = useState<ChangeFilter>("all");
  const [page, setPage] = useState(0);
  const [mobileDetail, setMobileDetail] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [positionWindow, setPositionWindow] = useState(180),
    [momentumWindow, setMomentumWindow] = useState(20);
  const [bounds, setBounds] = useState<MapBounds | null>(null);
  const [boundsOpen, setBoundsOpen] = useState(false);
  const [rangeDraft, setRangeDraft] = useState({
    xMin: "",
    xMax: "",
    yMin: "",
    yMax: "",
  });
  const query = useQuery({
    queryKey: ["trend-search", submitted],
    queryFn: () => api.searchTrends(submitted!),
    enabled: Boolean(submitted),
    staleTime: Infinity,
    placeholderData: submitted ? (last) => last : undefined,
    retry: false,
  });
  const result = query.data;
  const missingColumn = result?.query.columns?.some((column) => {
    const key = metricKey(column);
    return result.rows.some((row) => row.values[key] == null);
  });
  const validation = screenInputError(draft);
  const dirty = Boolean(
    result &&
      (validation ||
        hashKey([screenDraftToQuery(draft)]) !==
          hashKey([
            screenDraftToQuery(screenQueryToDraft(result.query, true)),
          ])),
  );
  const byCode = useMemo(
    () => orderedMatches(result?.rows ?? [], null),
    [result],
  );
  const sortedRows = useMemo(
    () => (order ? orderedMatches(byCode, order) : byCode),
    [byCode, order],
  );
  const rows = useMemo(
    () =>
      sortedRows.filter((row) =>
        `${row.symbol} ${row.name} ${row.industry ?? ""}`
          .toLowerCase()
          .includes(search.trim().toLowerCase()),
      ),
    [sortedRows, search],
  );
  const missingRows = (result?.missing_rows ?? []).filter((row) =>
    `${row.symbol} ${row.name}`.includes(search.trim()),
  );
  const sortedChanges = useMemo(
    () =>
      [...(result?.comparison?.rows ?? [])].sort((a, b) =>
        a.symbol.localeCompare(b.symbol),
      ),
    [result],
  );
  const changeRows = useMemo(
    () =>
      sortedChanges.filter(
        (row) =>
          (changeFilter === "all" || row.status === changeFilter) &&
          `${row.symbol} ${row.name} ${row.industry ?? ""}`
            .toLowerCase()
            .includes(search.trim().toLowerCase()),
      ),
    [sortedChanges, changeFilter, search],
  );
  const selectedRow = result?.rows.find((row) => row.symbol === selectedSymbol);
  const selectedChange = sortedChanges.find(
    (row) => row.symbol === selectedSymbol,
  );
  const selected = selectedRow ?? selectedChange;
  const listedItems =
    listMode === "changes"
      ? changeRows
      : listMode === "missing"
        ? missingRows
        : rows;
  const openChanges = (filter: ChangeFilter) => {
    setListMode("changes");
    setView("table");
    setChangeFilter(filter);
    setPage(0);
    setMobileDetail(false);
    const available = sortedChanges.filter(
      (row) =>
        (filter === "all" || row.status === filter) &&
        `${row.symbol} ${row.name} ${row.industry ?? ""}`
          .toLowerCase()
          .includes(search.trim().toLowerCase()),
    );
    if (!available.some((row) => row.symbol === selectedSymbol)) {
      setSelectedSymbol(null);
      explicitSelection.current = null;
    }
  };
  const mapRows: TrendPoint[] = useMemo(
    () =>
      rows.map((row) => {
        const x = row.positions[String(positionWindow)] ?? null,
          y = row.returns[String(momentumWindow)] ?? null;
        return {
          symbol: row.symbol,
          name: row.name,
          available: x != null && y != null,
          date: row.date,
          x,
          y,
        };
      }),
    [rows, positionWindow, momentumWindow],
  );
  useEffect(() => {
    // 入口传入的查询只应用一次，刷新或从个股页返回时继续当前编辑。
    if (location.state?.discoveryQuery)
      void navigate(location.pathname, { replace: true, state: null });
  }, [location.pathname, location.state, navigate]);
  useEffect(() => {
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify({ draft, submitted, previous }),
      );
    } catch {
      /* 当前筛选仍可正常运行。 */
    }
  }, [draft, submitted, previous]);
  useEffect(() => {
    if (result && !query.isFetching) {
      const next =
        byCode.find((row) => row.symbol === explicitSelection.current) ??
        sortedChanges.find((row) => row.symbol === explicitSelection.current);
      if (!next) explicitSelection.current = null;
      setSelectedSymbol(next?.symbol ?? null);
      const currentIndex = next
        ? byCode.findIndex((row) => row.symbol === next.symbol)
        : -1;
      if (next && currentIndex < 0) {
        setListMode("changes");
        setView("table");
        setChangeFilter("all");
      }
      setPage(
        next
          ? Math.floor(
              (currentIndex >= 0
                ? currentIndex
                : sortedChanges.findIndex(
                    (row) => row.symbol === next.symbol,
                  )) / 10,
            )
          : 0,
      );
      setBounds(null);
    }
    if (scrollOnResult.current && !query.isFetching) {
      scrollOnResult.current = false;
      resultsRef.current?.scrollIntoView?.({ block: "start" });
    }
  }, [result, query.isFetching, byCode, sortedChanges]);
  const resetList = () => {
    loadResult.reset();
    setOrder(null);
    setSearch("");
    setPage(0);
    setListMode("matches");
    setChangeFilter("all");
    setBounds(null);
    setMobileDetail(false);
    setFeedback("");
  };
  const run = (next = screenDraftToQuery(draft)) => {
    // 明确执行始终读当前缓存；返回页面仍可复用未主动重跑的结果。
    void client.invalidateQueries({
      queryKey: ["trend-search", next],
      exact: true,
      refetchType: "none",
    });
    resetList();
    sync.reset();
    setSubmitted(next);
    scrollOnResult.current = true;
    if (hashKey([next]) === hashKey([submitted])) void query.refetch();
  };
  const sync = useMutation({
    mutationFn: api.syncTrend,
    onSuccess: ({ as_of }, request) => {
      for (const key of [
        "trend-search",
        "discovery",
        "trend-evidence",
        "discovery-data-plan",
      ])
        void client.invalidateQueries({ queryKey: [key], refetchType: "none" });
      const next = { ...request, as_of };
      setDraft(screenQueryToDraft(next, draft.literal));
      run(next);
    },
  });
  const switchScreen = (
    next: ScreenerDraft,
    search: TrendSearchQuery | null,
  ) => {
    resetList();
    sync.reset();
    explicitSelection.current = null;
    setSelectedSymbol(null);
    setView("table");
    setSubmitted(search);
    setDraft(next);
    window.scrollTo(0, 0);
  };
  const recheck = (codes: string[], asOf: string, imported: boolean) => {
    setPrevious([
      ...previous,
      { draft, submitted, imported, asOf, count: codes.length },
    ]);
    switchScreen(
      {
        ...blankScreenDraft(),
        universe: "codes",
        codes: codes.join(", "),
        asOf,
        ...(!imported && {
          columns: draft.columns,
          swingReversal: draft.swingReversal,
        }),
      },
      null,
    );
  };
  const loadResult = useMutation({
    mutationFn: readTrendResult,
    onSuccess: (scope) => recheck(scope.codes!, scope.as_of!, true),
  });
  const busy = query.isFetching || sync.isPending || loadResult.isPending;
  const pick = (symbol: string) => {
    explicitSelection.current = symbol;
    setSelectedSymbol(symbol);
    setMobileDetail(true);
    requestAnimationFrame(() => {
      detailRef.current?.scrollIntoView?.({ block: "start" });
      detailRef.current
        ?.querySelector<HTMLButtonElement>("button")
        ?.focus({ preventScroll: true });
    });
  };
  const backToResults = () => {
    setMobileDetail(false);
    setSelectedSymbol(null);
    explicitSelection.current = null;
    requestAnimationFrame(() => {
      const source =
        document.getElementById(`trend-stock-${selectedSymbol}`) ??
        document.getElementById("trend-result-title");
      source?.focus();
    });
  };
  const openHistory = () => {
    if (result && result.query.conditions?.length)
      navigate("/studies/new", {
        state: {
          query: historicalQuery(result, summary(result.query).slice(0, 120)),
        },
      });
  };
  const shape = (row: TrendSearchRow) => {
    const existing = draft.conditions.find(
      (item) => item.field === "shape_distance",
    );
    if (!existing && draft.conditions.length >= MAX_METRICS) {
      setFeedback(`已有 ${MAX_METRICS} 项条件。请先移除一项，再加入形态条件。`);
      setMobileDetail(false);
      return;
    }
    const id =
      existing?.id ??
      Math.max(0, ...draft.conditions.map((item) => item.id)) + 1;
    setDraft({
      ...draft,
      conditions: existing
        ? draft.conditions
        : [
            ...draft.conditions,
            {
              id,
              field: "shape_distance",
              operator: "lte",
              value: "",
              window: "",
            },
          ],
      referenceSymbol: row.symbol,
      referenceDate: row.date,
    });
    setMobileDetail(false);
    setFeedback(`已将 ${row.name} 在 ${row.date} 的收盘路径设为参照。`);
    requestAnimationFrame(() =>
      document
        .getElementById(`trend-rule-${id}`)
        ?.querySelector("input")
        ?.focus(),
    );
  };
  const changeBounds = (value: MapBounds | null) => {
    setBounds(value);
    if (value)
      setRangeDraft(
        Object.fromEntries(
          Object.entries(value).map(([key, number]) => [key, String(number)]),
        ) as typeof rangeDraft,
      );
  };
  const boundsValid =
    Object.values(rangeDraft).every(
      (value) => value.trim() && Number.isFinite(Number(value)),
    ) &&
    Number(rangeDraft.xMin) >= 0 &&
    Number(rangeDraft.xMax) <= 100 &&
    Number(rangeDraft.xMin) < Number(rangeDraft.xMax) &&
    Number(rangeDraft.yMin) < Number(rangeDraft.yMax);
  const applyRegion = () => {
    if (!result || !bounds) return;
    const next: TrendSearchQuery = {
      ...result.query,
      as_of: result.as_of,
      conditions: [
        ...(result.query.conditions ?? []),
        {
          field: "position",
          window: positionWindow,
          operator: "gte",
          value: bounds.xMin,
        },
        {
          field: "position",
          window: positionWindow,
          operator: "lte",
          value: bounds.xMax,
        },
        {
          field: "return_pct",
          window: momentumWindow,
          operator: "gte",
          value: bounds.yMin,
        },
        {
          field: "return_pct",
          window: momentumWindow,
          operator: "lte",
          value: bounds.yMax,
        },
      ],
    };
    setDraft(screenQueryToDraft(next, draft.literal));
    setFeedback("框选已加入条件，确认后点击开始筛选。");
    window.scrollTo(0, 0);
  };
  return (
    <div
      className={`screener-page${mobileDetail && selected ? " screener-page--detail" : ""}`}
    >
      {parent && (
        <div className="narrowed-screen">
          <button
            type="button"
            className="small-link"
            disabled={busy}
            onClick={() => {
              setPrevious(previous.slice(0, -1));
              switchScreen(parent.draft, parent.submitted);
            }}
          >
            <ArrowLeft size={14} /> 返回上次筛选
          </button>
          <span>
            {parent.imported
              ? `已在本机导入 ${parent.asOf} 命中的 ${parent.count} 只，未上传到外部或自动筛选。`
              : `上次筛选于 ${parent.asOf} 命中 ${parent.count} 只。`}
            可在「范围与日期」修改复筛日期。
          </span>
        </div>
      )}
      {loadResult.isPending && <Loading>正在本机核对筛选结果。</Loading>}
      {loadResult.error && (
        <Notice error>{errorMessage(loadResult.error)}</Notice>
      )}
      <TrendFilters
        key={previous.length}
        draft={draft}
        result={result}
        busy={busy}
        onChange={setDraft}
        onRun={() => run()}
        onImport={(file) => loadResult.mutate(file)}
        onFeedback={setFeedback}
      />
      <div className="screener-layout">
        <section className="screener-results" ref={resultsRef}>
          {feedback ? <Notice>{feedback}</Notice> : null}
          {sync.isPending && (
            <Loading>正在补充筛选所需的行情，完成后将自动重新筛选。</Loading>
          )}
          {sync.error && (
            <Notice error>
              {errorMessage(sync.error)} <Link to="/data">检查数据来源</Link>
            </Notice>
          )}
          {query.error ? (
            <Notice error>
              {errorMessage(query.error)}
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => void query.refetch()}
              >
                重试
              </Button>
              <Link to="/data">检查数据来源</Link>
            </Notice>
          ) : null}
          {query.isFetching && result ? (
            <Loading>
              正在重新筛选，下方仍显示 {result.as_of} 的上次结果。
            </Loading>
          ) : null}
          {!result && query.isFetching && submitted ? (
            <div className="screener-pending">
              <h2>{summary(submitted)}</h2>
              <p>
                {UNIVERSE_LABELS[submitted.universe]}
                {submitted.universe === "codes"
                  ? ` · ${submitted.codes?.length ?? 0} 只股票`
                  : ""}
                {submitted.industries?.length
                  ? ` · ${submitted.industries.join("、")}`
                  : ""}{" "}
                {submitted.boards?.length
                  ? ` · ${submitted.boards.map((board) => BOARD_LABELS[board]).join("、")}`
                  : ""}
                · {submitted.as_of ?? "最近完整交易日"}
              </p>
              <Loading>正在读取日线并核对当前条件，不计算历史样本。</Loading>
            </div>
          ) : !result ? null : (
            <div className="screen-result-body" aria-busy={busy} inert={busy}>
              <header className="screen-result-heading">
                <h2 id="trend-result-title" tabIndex={-1}>
                  {summary(result.query)}
                </h2>
                <span className="result-data-date">数据日 {result.as_of}</span>
                {byCode.length > 0 && (
                  <Button
                    variant="secondary"
                    disabled={busy || dirty}
                    onClick={() =>
                      recheck(
                        byCode.map((row) => row.symbol),
                        result.as_of,
                        false,
                      )
                    }
                  >
                    复筛全部 {byCode.length} 只命中股 <ArrowRight size={14} />
                  </Button>
                )}
                <button
                  type="button"
                  className="small-link"
                  onClick={() => window.scrollTo(0, 0)}
                >
                  修改条件
                </button>
              </header>
              <div className="screen-coverage">
                <span>
                  范围 <b>{number(result.coverage.total, 0)}</b>
                </span>
                <span>
                  可判定 <b>{number(result.coverage.evaluated, 0)}</b>
                </span>
                {result.query.exclude_st && (
                  <span>
                    按名称排除{" "}
                    <b>{number(result.coverage.excluded_st ?? 0, 0)}</b>
                  </span>
                )}
                <button
                  type="button"
                  className={listMode === "matches" ? "active" : ""}
                  onClick={() => {
                    setListMode("matches");
                    setPage(0);
                  }}
                >
                  匹配 <b>{number(result.coverage.matched, 0)}</b>
                </button>
                <button
                  type="button"
                  className={listMode === "missing" ? "active" : ""}
                  onClick={() => {
                    setListMode("missing");
                    setView("table");
                    setPage(0);
                  }}
                >
                  缺口 <b>{number(result.coverage.missing, 0)}</b>
                </button>
              </div>
              {result.comparison ? (
                <ComparisonSummary
                  comparison={result.comparison}
                  currentDate={result.as_of}
                  active={listMode === "changes" ? changeFilter : null}
                  onSelect={openChanges}
                />
              ) : null}
              {dirty && !query.isFetching ? (
                <p className="result-stale-note">
                  条件已修改，点击
                  {draft.conditions.length ? "开始筛选" : "浏览当前范围"}
                  后更新结果。
                </p>
              ) : null}
              {!dirty &&
                Boolean(
                  result.coverage.missing ||
                    result.comparison?.coverage?.uncertain ||
                    missingColumn,
                ) && (
                  <div className="local-data-date">
                    <p>
                      {missingColumn && "部分展示列缺值，不影响命中。"}
                      可联网补充本次筛选所需的数据，仍按 {result.as_of} 核对。
                    </p>
                    <Button
                      variant="secondary"
                      disabled={busy}
                      onClick={() =>
                        sync.mutate({ ...result.query, as_of: result.as_of })
                      }
                    >
                      补齐行情并重筛
                    </Button>
                  </div>
                )}
              {result.common_data_date &&
              result.common_data_date !== result.as_of ? (
                <div className="local-data-date">
                  <p>
                    本地主要数据截至 <strong>{result.common_data_date}</strong>
                    （{result.common_data_count} 只）。当前请求仍按{" "}
                    {result.as_of} 判断。
                  </p>
                  <Button
                    variant="secondary"
                    onClick={() => {
                      const next = {
                        ...result.query,
                        as_of: result.common_data_date,
                      };
                      setDraft(screenQueryToDraft(next, draft.literal));
                      run(next);
                    }}
                  >
                    查看这一天
                  </Button>
                  <Link className="small-link" to="/data">
                    更新数据
                  </Link>
                </div>
              ) : null}
              <div className="screen-result-toolbar">
                <div
                  className="screen-view-switch"
                  role="group"
                  aria-label="结果视图"
                >
                  <button
                    type="button"
                    aria-pressed={view === "table" && listMode === "matches"}
                    onClick={() => {
                      setView("table");
                      setListMode("matches");
                      setPage(0);
                    }}
                  >
                    <List size={16} />
                    表格
                  </button>
                  <button
                    type="button"
                    aria-pressed={view === "map" && listMode === "matches"}
                    onClick={() => {
                      setView("map");
                      setListMode("matches");
                    }}
                  >
                    <ChartScatter size={16} />
                    地图
                  </button>
                  {result.comparison ? (
                    <button
                      type="button"
                      aria-pressed={listMode === "changes"}
                      onClick={() => openChanges("all")}
                    >
                      变化明细
                    </button>
                  ) : null}
                </div>
                <div className="result-download">
                  <button
                    type="button"
                    className="small-link"
                    title="下载完整 JSON，含原始范围和全部命中，可交给 kan trend --from-result 复筛"
                    onClick={() => downloadJson(result, `trend-${result.as_of}.json`)}
                  >
                    <Download size={14} />
                    下载结果
                  </button>
                  <span>含原范围 {result.scope_codes.length} 只代码</span>
                </div>
                <label className="search-field">
                  <Search size={15} />
                  <input
                    aria-label="搜索筛选结果"
                    placeholder="搜索代码或名称"
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(0);
                    }}
                  />
                </label>
              </div>
              {selected &&
              (listMode === "missing" ||
                !(
                  view === "map" && listMode === "matches"
                    ? rows
                    : listedItems.slice(page * 10, (page + 1) * 10)
                ).some((row) => row.symbol === selected.symbol)) ? (
                <div className="screen-retained-selection">
                  <span>
                    详情保留：{selected.name} {selected.symbol}
                    （不在当前显示范围）
                  </span>
                  <button
                    type="button"
                    className="small-link"
                    onClick={() => {
                      setSearch("");
                      setView("table");
                      const inChanges = Boolean(
                        selectedChange &&
                          (listMode === "changes" || !selectedRow),
                      );
                      setListMode(inChanges ? "changes" : "matches");
                      setChangeFilter("all");
                      const ordered = inChanges ? sortedChanges : sortedRows;
                      setPage(
                        Math.floor(
                          ordered.findIndex(
                            (row) => row.symbol === selected.symbol,
                          ) / 10,
                        ),
                      );
                    }}
                  >
                    定位此行
                  </button>
                </div>
              ) : null}
              {listMode === "changes" && result.comparison ? (
                <TrendChangesTable
                  rows={changeRows.slice(page * 10, (page + 1) * 10)}
                  currentDate={result.as_of}
                  previousDate={result.comparison.as_of}
                  selected={selectedSymbol}
                  onSelect={pick}
                />
              ) : view === "map" && listMode === "matches" ? (
                <div className="screen-map">
                  <div className="screen-map-axes">
                    <label>
                      横轴位置
                      <select
                        value={positionWindow}
                        onChange={(e) => {
                          setPositionWindow(Number(e.target.value));
                          setBounds(null);
                        }}
                      >
                        {[30, 60, 180].map((period) => (
                          <option value={period} key={period}>
                            {period}日位置
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      纵轴涨跌
                      <select
                        value={momentumWindow}
                        onChange={(e) => {
                          setMomentumWindow(Number(e.target.value));
                          setBounds(null);
                        }}
                      >
                        {[5, 20, 60].map((period) => (
                          <option value={period} key={period}>
                            {period}日涨跌
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      className="small-link"
                      onClick={() => setBoundsOpen(!boundsOpen)}
                    >
                      输入框选范围
                    </button>
                  </div>
                  <TrendScatter
                    rows={mapRows}
                    selected={
                      mapRows.find((row) => row.symbol === selectedSymbol) ??
                      null
                    }
                    positionWindow={positionWindow}
                    momentumWindow={momentumWindow}
                    bounds={bounds}
                    onBounds={changeBounds}
                    onSelect={(row) => pick(row.symbol)}
                  />
                  <p className="field-hint">
                    同一批匹配：{rows.length}只，当前坐标可绘制
                    {mapRows.filter((row) => row.available).length}
                    只。坐标缺失不会改变筛选结果。
                  </p>
                  {boundsOpen ? (
                    <form
                      className="screen-map-bounds"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (boundsValid)
                          changeBounds({
                            xMin: Number(rangeDraft.xMin),
                            xMax: Number(rangeDraft.xMax),
                            yMin: Number(rangeDraft.yMin),
                            yMax: Number(rangeDraft.yMax),
                          });
                      }}
                    >
                      {(
                        [
                          ["xMin", "位置下限"],
                          ["xMax", "位置上限"],
                          ["yMin", "涨跌下限"],
                          ["yMax", "涨跌上限"],
                        ] as const
                      ).map(([field, label]) => (
                        <label key={field}>
                          {label}
                          <input
                            type="number"
                            step="any"
                            value={rangeDraft[field]}
                            onChange={(e) =>
                              setRangeDraft({
                                ...rangeDraft,
                                [field]: e.target.value,
                              })
                            }
                          />
                        </label>
                      ))}
                      <Button type="submit" disabled={!boundsValid}>
                        应用范围
                      </Button>
                    </form>
                  ) : null}
                  {bounds ? (
                    <div className="screen-region">
                      <p>
                        {positionWindow}日位置 {bounds.xMin}%–{bounds.xMax}% ·{" "}
                        {momentumWindow}日涨跌 {bounds.yMin}%–{bounds.yMax}%
                      </p>
                      <Button
                        variant="secondary"
                        disabled={
                          Boolean(dirty) ||
                          (result.query.conditions?.length ?? 0) >
                            MAX_METRICS - 4
                        }
                        onClick={applyRegion}
                      >
                        把框选加入筛选条件
                      </Button>
                    </div>
                  ) : null}
                </div>
              ) : listMode === "missing" ? (
                <div className="table-scroll">
                  <table className="trend-result-table">
                    <thead>
                      <tr>
                        <th>股票</th>
                        <th>无法判定的原因</th>
                      </tr>
                    </thead>
                    <tbody>
                      {missingRows
                        .slice(page * 10, (page + 1) * 10)
                        .map((row) => (
                          <tr key={row.symbol}>
                            <td>
                              <strong>{row.name}</strong>
                              <small>{row.symbol}</small>
                            </td>
                            <td>{row.reason}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                  {!missingRows.length ? (
                    <Empty
                      title={
                        search ? "没有符合搜索的缺口" : "当前范围没有数据缺口"
                      }
                    />
                  ) : null}
                </div>
              ) : rows.length ? (
                <TrendMatches
                  rows={rows.slice(page * 10, (page + 1) * 10)}
                  conditions={result.query.conditions ?? []}
                  columns={result.query.columns}
                  selected={selectedSymbol}
                  onSelect={pick}
                  order={order}
                  onOrder={(next) => {
                    setOrder(next);
                    setPage(0);
                  }}
                />
              ) : (
                <Empty
                  title={
                    !result.coverage.total
                      ? "当前范围没有股票"
                      : !result.coverage.evaluated
                        ? "这个截止日暂无可判断的行情"
                        : search
                          ? "没有符合名称搜索的结果"
                          : "可判断的股票中没有匹配"
                  }
                >
                  {search ? (
                    <Button variant="secondary" onClick={() => setSearch("")}>
                      清空搜索
                    </Button>
                  ) : !result.coverage.evaluated && result.coverage.total ? (
                    <Link className="button button--secondary" to="/data">
                      准备行情
                    </Link>
                  ) : (
                    <p>调整范围或条件后可以重新筛选。</p>
                  )}
                </Empty>
              )}
              {(view === "table" || listMode !== "matches") &&
              listedItems.length > 10 ? (
                <div className="pagination">
                  <span>共 {listedItems.length} 条 · 每页 10 条</span>
                  <Button
                    variant="ghost"
                    disabled={!page}
                    onClick={() => setPage(page - 1)}
                  >
                    <ChevronLeft size={14} />
                    上一页
                  </Button>
                  <strong>{page + 1}</strong>
                  <Button
                    variant="ghost"
                    disabled={(page + 1) * 10 >= listedItems.length}
                    onClick={() => setPage(page + 1)}
                  >
                    下一页
                    <ChevronRight size={14} />
                  </Button>
                </div>
              ) : null}
              {Boolean(result.query.conditions?.length) && (
                <div className="screen-history-action">
                  <Button
                    variant="secondary"
                    disabled={dirty || !result.scope_codes.length}
                    onClick={openHistory}
                  >
                    核对历史 / 保存研究 <ArrowRight size={14} />
                  </Button>
                  <p>先确认历史范围与观察窗口，再运行并保存研究。</p>
                </div>
              )}
              {Boolean(result.query.conditions?.length) && (
                <TrendProgramActions
                  key={query.dataUpdatedAt}
                  source={result.query}
                  asOf={result.as_of}
                  disabled={dirty || busy}
                />
              )}
              {result.warnings.length ? (
                <details className="screen-warnings">
                  <summary>数据说明（{result.warnings.length}）</summary>
                  {result.warnings.map((warning) => (
                    <p key={warning}>{warning}</p>
                  ))}
                </details>
              ) : null}
              <p className="screen-disclaimer">
                仅展示指定范围和条件下的历史行情，不构成投资建议。
              </p>
            </div>
          )}
        </section>
        {selected && result ? (
          <div className="trend-detail-holder" ref={detailRef} inert={busy}>
            <TrendStockDetail
              key={`${selected.symbol}-${result.as_of}-${result.comparison?.as_of ?? ""}`}
              selection={selected}
              row={selectedRow}
              comparison={selectedChange}
              comparisonDate={result.comparison?.as_of}
              currentDate={result.as_of}
              revision={query.dataUpdatedAt}
              query={{ ...result.query, as_of: result.as_of }}
              busy={busy || dirty}
              onBack={backToResults}
              onHistory={openHistory}
              onShape={shape}
            />
          </div>
        ) : null}
      </div>
    </div>
  );
}
