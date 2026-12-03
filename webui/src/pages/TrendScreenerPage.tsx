import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Filter,
  Layers3,
  List,
  MapPin,
  Search,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  api,
  type SavedTrendSearch,
  type StudyCondition,
  type TrendSearchQuery,
  type TrendSearchRow,
} from "../api/client";
import {
  ComparisonSummary,
  TrendChangesTable,
  type ChangeFilter,
} from "../components/TrendComparison";
import { TrendMetricLibrary } from "../components/TrendMetricLibrary";
import "../styles/trend-workspace.css";
import { SwingSettings } from "../components/SwingSettings";
import { TrendConditionBuilder } from "../components/TrendConditionBuilder";
import {
  PriceSparkline,
  segmentLabel,
  TrendStockDetail,
} from "../components/TrendStockDetail";
import {
  TrendScatter,
  type MapBounds,
  type TrendPoint,
} from "../components/TrendScatter";
import { Button, Empty, Loading, Notice } from "../components/ui";
import { conditionLabel, conditionText, ENUM_VALUES, fieldValue, parseCodes, SWING_FIELDS, UNIVERSE_LABELS } from "../lib/study";
import {
  blankScreenDraft,
  conditionsToDraft,
  comparisonInputError,
  historicalQuery,
  screenDraftToQuery,
  screenInputError,
  screenQueryToDraft,
  type ScreenerDraft,
} from "../lib/screener";
import { errorMessage, number, percent } from "../lib/format";

const storageKey = "manmankan.trend-screen.v4";
function remembered(): {
  draft: ScreenerDraft;
  submitted: TrendSearchQuery | null;
} {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (
      saved?.draft &&
      Array.isArray(saved.draft.conditions) &&
      typeof saved.draft.industries === "string"
    )
      return saved;
  } catch {
    /* 没有有效草稿时从空白问题开始。 */
  }
  return { draft: blankScreenDraft(), submitted: null };
}
function summary(query: TrendSearchQuery) {
  if (!query.conditions?.length) return "浏览当前股票池";
  return conditionsToDraft(query.conditions)
    .map((item) => {
      if (
        [
          "up_days",
          "down_days",
          "previous_up_days",
          "previous_down_days",
          "bull_days",
          "bear_days",
          "joint_up_days",
        ].includes(item.field)
      ) {
        const labels: Record<string, string> = {
          up_days: "连续上涨",
          down_days: "连续下跌",
          previous_up_days: "先连续上涨",
          previous_down_days: "先连续下跌",
          bull_days: "连续收阳",
          bear_days: "连续收阴",
          joint_up_days: "连续收阳且上涨",
        };
        return `${labels[item.field]}${item.operator === "gte" ? "至少 " : item.operator === "eq" ? "恰好 " : item.operator === "lte" ? "1–" : ""}${item.value} 天`;
      }
      return conditionText({
        field: item.field as NonNullable<
          TrendSearchQuery["conditions"]
        >[number]["field"],
        operator: item.operator,
        value: Number(item.value),
        window: item.window ? Number(item.window) : null,
      });
    })
    .join(" · ");
}

export function TrendScreenerPage() {
  const navigate = useNavigate(),
    client = useQueryClient();
  const location = useLocation();
  const [initial] = useState(() => {
    const query = location.state?.discoveryQuery as TrendSearchQuery | undefined;
    return query
      ? { draft: screenQueryToDraft(query), submitted: query }
      : remembered();
  });
  const [draft, setDraft] = useState(initial.draft);
  const [submitted, setSubmitted] = useState<TrendSearchQuery | null>(
    initial.submitted,
  );
  const [catalogOpen, setCatalogOpen] = useState(!initial.submitted);
  const catalogRef = useRef<HTMLDivElement>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  const [search, setSearch] = useState("");
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const explicitSelection = useRef<string | null>(null);
  const [view, setView] = useState<"table" | "map">("table");
  const [listMode, setListMode] = useState<"matches" | "missing" | "changes">(
    "matches",
  );
  const [changeFilter, setChangeFilter] = useState<ChangeFilter>("all");
  const [page, setPage] = useState(0);
  const [editorOpen, setEditorOpen] = useState(!initial.submitted && initial.draft.conditions.length > 0);
  const [mobileDetail, setMobileDetail] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false),
    [saveTitle, setSaveTitle] = useState("");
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
    placeholderData: (previous) => previous,
    retry: false,
  });
  const result = query.data;
  const saved = useQuery({
    queryKey: ["saved-trends"],
    queryFn: api.savedTrends,
    staleTime: Infinity,
    retry: false,
  });
  const save = useMutation({
    mutationFn: () =>
      api.saveTrend(saveTitle.trim(), screenDraftToQuery(draft)),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["saved-trends"] });
      setSaveOpen(false);
      setSaveTitle("");
      setFeedback(`已保存筛选「${saveTitle.trim()}」。`);
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteSavedTrend(id),
    onSuccess: () =>
      void client.invalidateQueries({ queryKey: ["saved-trends"] }),
  });
  const validation = screenInputError(draft);
  const dirty = Boolean(
    result &&
      (validation ||
        JSON.stringify(screenDraftToQuery(draft)) !==
          JSON.stringify(screenDraftToQuery(screenQueryToDraft(result.query)))),
  );
  const sortedRows = useMemo(
    () =>
      [...(result?.rows ?? [])].sort((a, b) =>
        a.symbol.localeCompare(b.symbol),
      ),
    [result],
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
  const metricColumns = useMemo(() => {
    const columns = new Map<string, StudyCondition>();
    for (const condition of result?.query.conditions ?? []) {
      const key = condition.window ? `${condition.field}.${condition.window}` : condition.field;
      columns.set(key, condition);
    }
    return Array.from(columns.entries());
  }, [result]);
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
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify({ draft, submitted }),
      );
    } catch {
      /* 当前筛选仍可正常运行。 */
    }
  }, [draft, submitted]);
  useEffect(() => {
    if (result && !query.isFetching) {
      const retained =
        sortedRows.find((row) => row.symbol === explicitSelection.current) ??
        sortedChanges.find((row) => row.symbol === explicitSelection.current);
      const next = retained;
      if (!retained) explicitSelection.current = null;
      setSelectedSymbol(next?.symbol ?? null);
      const currentIndex = next
        ? sortedRows.findIndex((row) => row.symbol === next.symbol)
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
      if (window.innerWidth > 700) window.scrollTo(0, 0);
    }
  }, [result, query.isFetching, sortedRows, sortedChanges]);
  const update = <K extends keyof ScreenerDraft>(
    key: K,
    value: ScreenerDraft[K],
  ) => setDraft((previous) => ({ ...previous, [key]: value }));
  const openCatalog = () => {
    setCatalogOpen(true);
    setEditorOpen(false);
    setMobileDetail(false);
    requestAnimationFrame(() => catalogRef.current?.querySelector("input")?.focus());
  };
  const addMetrics = (fields: StudyCondition["field"][]) => {
    if (draft.conditions.length + fields.length > 10) return;
    const firstId = Math.max(0, ...draft.conditions.map((item) => item.id)) + 1;
    update("conditions", [...draft.conditions, ...fields.map((field, index) => ({
      id: firstId + index,
      field,
      operator: ENUM_VALUES[field] ? "eq" as const : field === "shape_distance" ? "lte" as const : "gte" as const,
      value: "",
      window: "",
    }))]);
    setEditorOpen(true);
    setMobileDetail(false);
    if (result) setCatalogOpen(false);
    setFeedback("");
    requestAnimationFrame(() => {
      document.getElementById(`trend-rule-${firstId}`)?.querySelector<HTMLElement>("input, select[aria-label$='波段状态']")?.focus();
    });
  };
  const run = (next = screenDraftToQuery(draft)) => {
    // 明确执行始终读当前缓存；返回页面仍可复用未主动重跑的结果。
    void client.invalidateQueries({
      queryKey: ["trend-search", next],
      exact: true,
      refetchType: "none",
    });
    setCatalogOpen(false);
    setSubmitted(next);
    setSearch("");
    setPage(0);
    setListMode("matches");
    setChangeFilter("all");
    setBounds(null);
    setEditorOpen(false);
    setMobileDetail(false);
    setFeedback("");
    window.scrollTo(0, 0);
    if (JSON.stringify(next) === JSON.stringify(submitted))
      void query.refetch();
  };
  const browse = () => {
    const next = {
      ...screenDraftToQuery({ ...draft, conditions: [] }),
      reference: null,
    };
    run(next);
  };
  const pick = (symbol: string) => {
    explicitSelection.current = symbol;
    setSelectedSymbol(symbol);
    setMobileDetail(true);
    requestAnimationFrame(() => detailRef.current?.querySelector<HTMLButtonElement>("button")?.focus());
  };
  const backToResults = () => {
    setMobileDetail(false);
    setSelectedSymbol(null);
    explicitSelection.current = null;
    requestAnimationFrame(() => {
      const source = document.getElementById(`trend-stock-${selectedSymbol}`) ??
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
  const loadSaved = (item: SavedTrendSearch) => {
    setDraft(screenQueryToDraft(item.query));
    setCatalogOpen(!result);
    setEditorOpen(true);
    setMobileDetail(false);
    setFeedback(`已载入「${item.title}」，点击开始筛选查看当前匹配。`);
  };
  const shape = (row: TrendSearchRow) => {
    const existing = draft.conditions.find((item) => item.field === "shape_distance");
    if (!existing && draft.conditions.length >= 10) {
      setFeedback("已有 10 项条件。请先移除一项，再加入形态条件。");
      setMobileDetail(false);
      setEditorOpen(true);
      return;
    }
    const id = existing?.id ?? Math.max(0, ...draft.conditions.map((item) => item.id)) + 1;
    setDraft({
      ...draft,
      conditions: existing ? draft.conditions : [...draft.conditions, {
        id, field: "shape_distance", operator: "lte", value: "", window: "",
      }],
      referenceSymbol: row.symbol,
      referenceDate: row.date,
    });
    setCatalogOpen(false);
    setEditorOpen(true);
    setMobileDetail(false);
    setFeedback(`已将 ${row.name} 在 ${row.date} 的收盘路径设为参照。`);
    requestAnimationFrame(() => document.getElementById(`trend-rule-${id}`)?.querySelector("input")?.focus());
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
    setDraft(screenQueryToDraft(next));
    setEditorOpen(true);
    setFeedback("框选已转成可见的位置与涨幅条件，确认后点击开始筛选。");
  };
  const scopeError =
    comparisonInputError(draft) ||
    (draft.universe === "codes" &&
      (!parseCodes(draft.codes).length ||
        parseCodes(draft.codes).some((code) => !/^\d{6}$/.test(code))));
  return (
    <div
      className={`screener-page${catalogOpen && !query.isFetching ? " screener-page--catalog" : ""}${editorOpen ? " screener-page--editing" : ""}${mobileDetail && selected ? " screener-page--detail" : ""}`}
    >
      <header className="screener-heading">
        <h1>趋势筛选</h1>
        <p>用自己的条件筛选股票，再逐只核对匹配当日的价格与走势。</p>
      </header>
      <button
        className="mobile-filter-toggle"
        type="button"
        aria-expanded={editorOpen}
        onClick={() => {
          setEditorOpen(!editorOpen);
          setMobileDetail(false);
        }}
      >
        <Filter size={16} />
        筛选条件（{draft.conditions.length}）
        <span>{editorOpen ? "收起" : "编辑条件"}</span>
      </button>
      <div className="screener-layout">
        <aside className={`screener-editor${editorOpen ? " is-open" : ""}`}>
          <div className="screen-editor-scroll">
            <form
              id="trend-filter-form"
              onSubmit={(e) => {
                e.preventDefault();
                if (!validation && !query.isFetching) run();
              }}
            >
              <fieldset disabled={query.isFetching}>
                <div className="rule-editor-title"><h2><Layers3 size={18} />筛选条件</h2><span>{draft.conditions.length} 项</span></div>
                {!draft.conditions.length && <p className="rule-empty">从指标目录加入第一项条件。</p>}
                <TrendConditionBuilder
                  onAdd={openCatalog}
                  conditions={draft.conditions}
                  onChange={(items) => update("conditions", items)}
                />
                {draft.conditions.some((item) => item.field && SWING_FIELDS.has(item.field)) ? (
                  <SwingSettings value={draft.swingReversal} onChange={(value) => update("swingReversal", value)} />
                ) : null}
                {draft.conditions.some(
                  (item) => item.field === "shape_distance",
                ) ? (
                  <div className="trend-reference">
                    <label>
                      参照股票
                      <input
                        value={draft.referenceSymbol}
                        maxLength={6}
                        placeholder="6位股票代码"
                        onChange={(e) =>
                          update("referenceSymbol", e.target.value)
                        }
                      />
                    </label>
                    <label>
                      参照截止日
                      <input
                        type="date"
                        value={draft.referenceDate}
                        onChange={(e) =>
                          update("referenceDate", e.target.value)
                        }
                      />
                    </label>
                    <p className="field-hint">
                      相似度采用归一收盘的均方根距离，不代表后续走势相同。
                    </p>
                  </div>
                ) : null}
                <details className="rule-scope">
                  <summary>范围与日期<small>{UNIVERSE_LABELS[draft.universe]} · {draft.asOf || "最近完整交易日"}</small></summary>
                  <div className="rule-scope-inputs">
                <label>
                  筛选范围
                  <select
                    value={draft.universe}
                    onChange={(e) => {
                      update(
                        "universe",
                        e.target.value as ScreenerDraft["universe"],
                      );
                      update("industries", "");
                    }}
                  >
                    {Object.entries(UNIVERSE_LABELS).map(([value, label]) => (
                      <option value={value} key={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                {draft.universe === "codes" ? (
                  <label>
                    股票代码
                    <textarea
                      value={draft.codes}
                      onChange={(e) => update("codes", e.target.value)}
                      placeholder="填写6位代码，多个代码用逗号分隔"
                      rows={2}
                    />
                  </label>
                ) : draft.universe === "personal" ? (
                  <Link className="small-link" to="/data">
                    管理个人池 <ArrowRight size={13} />
                  </Link>
                ) : null}
                <label>
                  截止日期
                  <input
                    type="date"
                    aria-label="截止日期"
                    value={draft.asOf}
                    onChange={(e) => update("asOf", e.target.value)}
                  />
                  <small>留空使用最近完整交易日</small>
                </label>
                <label>
                  风险警示范围
                  <span><input type="checkbox" checked={Boolean(draft.excludeSt)}
                    onChange={(event) => update("excludeSt", event.target.checked)} /> 排除当前简称含 ST 或退市标记的股票</span>
                </label>
                <label className="comparison-setting">
                  两日对比
                  <select
                    aria-label="两日对比"
                    value={draft.compareMode}
                    onChange={(e) =>
                      update(
                        "compareMode",
                        e.target.value as ScreenerDraft["compareMode"],
                      )
                    }
                  >
                    <option value="none">不对比</option>
                    <option value="previous_session">与上一交易日对比</option>
                    <option value="date">指定对照日期</option>
                  </select>
                  <small>看哪些新出现、持续匹配或已退出</small>
                </label>
                {draft.compareMode === "date" ? (
                  <label>
                    对照日期
                    <input
                      type="date"
                      value={draft.compareDate}
                      max={draft.asOf || undefined}
                      onChange={(e) => update("compareDate", e.target.value)}
                    />
                  </label>
                ) : null}
                <label>
                  行业
                  <input
                    list="trend-industry-options"
                    aria-label="筛选行业"
                    value={draft.industries}
                    placeholder="全部行业"
                    onChange={(event) => update("industries", event.target.value)}
                  />
                  <datalist id="trend-industry-options">
                    {result?.industries.map((industry) => (
                      <option key={industry.name} value={industry.name}>
                        {industry.total}只
                      </option>
                    ))}
                  </datalist>
                  <small>行业归属按当前股票池；多个行业用顿号分隔</small>
                </label>
                  </div>
                </details>
              </fieldset>
            </form>
            {saveOpen ? (
              <form
                className="save-screen-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (saveTitle.trim() && !validation && !save.isPending) save.mutate();
                }}
              >
                <label>
                  筛选名称
                  <input
                    autoFocus
                    value={saveTitle}
                    maxLength={120}
                    onChange={(e) => setSaveTitle(e.target.value)}
                    placeholder="给自己的条件命名"
                  />
                </label>
                <div className="button-row">
                  <Button
                    type="submit"
                    disabled={!saveTitle.trim() || Boolean(validation) || save.isPending}
                  >
                    确认保存
                  </Button>
                  <Button
                    variant="ghost"
                    type="button"
                    onClick={() => setSaveOpen(false)}
                  >
                    取消
                  </Button>
                </div>
              </form>
            ) : null}
            {save.error || remove.error || saved.error ? (
              <Notice error>
                {errorMessage(save.error || remove.error || saved.error)}
              </Notice>
            ) : null}
            <section className="saved-trends">
              <h3>已存筛选</h3>
              {saved.data?.length ? (
                saved.data.map((item) => (
                  <div key={item.id}>
                    <button
                      type="button"
                      className="saved-trend-name"
                      disabled={query.isFetching}
                      onClick={() => loadSaved(item)}
                    >
                      {item.title}
                      <small>{item.query.as_of ?? "最近完整交易日"}</small>
                    </button>
                    <button
                      className="icon-button"
                      type="button"
                      aria-label={`删除筛选 ${item.title}`}
                      disabled={remove.isPending}
                      onClick={() => {
                        if (window.confirm(`删除已存筛选「${item.title}」？`))
                          remove.mutate(item.id);
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))
              ) : (
                <p>保存你常用的条件，下次直接载入。</p>
              )}
            </section>
            <Link to="/data" className="small-link">
              行情与数据更新 <ArrowRight size={13} />
            </Link>
          </div>
          <div className="screen-filter-actions">
            <Button
              type="submit"
              form="trend-filter-form"
              className="screen-submit"
              disabled={Boolean(validation) || query.isFetching}
            >
              {query.isFetching ? "正在筛选" : "开始筛选"}
              <ArrowRight size={15} />
            </Button>
            <Button
              variant="secondary"
              type="button"
              disabled={Boolean(validation) || query.isFetching}
              onClick={() => {
                setSaveOpen(!saveOpen);
                setSaveTitle("");
              }}
            >
              <Bookmark size={15} />
              保存筛选
            </Button>
            {validation ? (
              <p className="field-hint">{validation}</p>
            ) : (
              <p className="field-hint">只查当前匹配，不计算历史或保存研究。</p>
            )}
          </div>
        </aside>
        <section className="screener-results">
          {feedback ? <Notice>{feedback}</Notice> : null}
          {query.error ? (
            <Notice error>
              {errorMessage(query.error)}
              <Button variant="ghost" onClick={() => void query.refetch()}>
                重试
              </Button>
            </Notice>
          ) : null}
          {query.isFetching && result ? (
            <Loading>
              {result
                ? `正在筛选新的条件；下方仍是 ${result.as_of} 的上次结果。`
                : "正在读取同一截止日的日线并核对条件，不计算历史样本。"}
            </Loading>
          ) : null}
          {catalogOpen && !query.isFetching ? (
            <div ref={catalogRef}>
              <TrendMetricLibrary
                count={draft.conditions.length}
                onPick={addMetrics}
                onBrowse={browse}
                browseDisabled={Boolean(scopeError)}
                onClose={result ? () => setCatalogOpen(false) : undefined}
              />
            </div>
          ) : !result && query.isFetching && submitted ? (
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
                · {submitted.as_of ?? "最近完整交易日"}
              </p>
              <Loading>正在读取日线并核对当前条件，不计算历史样本。</Loading>
            </div>
          ) : !result ? null : (
            <div
              className="screen-result-body"
              aria-busy={query.isFetching}
              inert={query.isFetching}
            >
              <header className="screen-result-heading">
                <h2 id="trend-result-title" tabIndex={-1}>{summary(result.query)}</h2>
                <span className="result-data-date">数据日 {result.as_of}</span>
              </header>
              <div className="screen-coverage">
                <span>
                  范围 <b>{number(result.coverage.total, 0)}</b>
                </span>
                <span>
                  可判定 <b>{number(result.coverage.evaluated, 0)}</b>
                </span>
                {result.query.exclude_st && <span>按名称排除 <b>{number(result.coverage.excluded_st ?? 0, 0)}</b></span>}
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
                  条件已修改，点击开始筛选后更新结果。
                </p>
              ) : null}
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
                      setDraft(screenQueryToDraft(next));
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
                    aria-pressed={view === "table" && listMode !== "changes"}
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
                    <MapPin size={16} />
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
                        disabled={(result.query.conditions?.length ?? 0) > 8}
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
                    <Empty title="当前范围没有数据缺口" />
                  ) : null}
                </div>
              ) : rows.length ? (
                <div className="table-scroll">
                  <table className="trend-result-table">
                    <thead>
                      <tr>
                        <th>股票</th>
                        {metricColumns.map(([key, condition]) => <th key={key}>{conditionLabel(condition)}</th>)}
                        <th>当前连续段</th>
                        <th>本段变化</th>
                        <th>近20日走势</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.slice(page * 10, (page + 1) * 10).map((row) => (
                        <tr
                          key={row.symbol}
                          className={
                            selectedSymbol === row.symbol ? "selected" : ""
                          }
                          onClick={() => pick(row.symbol)}
                        >
                          <td>
                            <button
                              type="button"
                              id={`trend-stock-${row.symbol}`}
                              className="stock-button"
                              aria-label={`查看 ${row.name} ${row.symbol}`}
                            >
                              <small>{row.symbol}</small>
                              <strong>{row.name}</strong>
                            </button>
                          </td>
                          {metricColumns.map(([key, condition]) => (
                            <td key={key} className="metric-actual">
                              {row.lower_bounds.includes(key) ? "≥ " : ""}{fieldValue(condition.field, row.values[key])}
                            </td>
                          ))}
                          <td><span className="segment-tag">{segmentLabel(row)}</span></td>
                          <td>{percent(row.current_segment?.return_pct, 2)}</td>
                          <td>
                            <PriceSparkline points={row.sparkline} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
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
                  <p>可核对数据缺口、调整条件或明确选择另一个数据日。</p>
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
              <div className="screen-history-action">
                <Button
                  variant="secondary"
                  disabled={
                    !result.query.conditions?.length ||
                    !result.scope_codes.length
                  }
                  onClick={openHistory}
                >
                  核对历史 / 保存研究 <ArrowRight size={14} />
                </Button>
                <p>先确认历史范围与观察窗口，再运行并保存研究。</p>
              </div>
              {result.warnings.length ? (
                <details className="screen-warnings">
                  <summary>数据说明（{result.warnings.length}）</summary>
                  {result.warnings.map((warning) => (
                    <p key={warning}>{warning}</p>
                  ))}
                </details>
              ) : null}
              <p className="screen-disclaimer">
                工具仅返回符合您设置规则的股票数据，不构成任何形式的推荐或建议。
              </p>
            </div>
          )}
        </section>
        {selected && result && !catalogOpen ? (
          <div className="trend-detail-holder" ref={detailRef} inert={query.isFetching}>
            <TrendStockDetail
              key={`${selected.symbol}-${result.as_of}-${result.comparison?.as_of ?? ""}`}
              selection={selected}
              row={selectedRow}
              comparison={selectedChange}
              comparisonDate={result.comparison?.as_of}
              currentDate={result.as_of}
              revision={query.dataUpdatedAt}
              query={{ ...result.query, as_of: result.as_of }}
              busy={query.isFetching}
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
