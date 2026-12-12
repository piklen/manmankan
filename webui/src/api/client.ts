import type { components } from "./schema";
import { sessionToken } from "./session";

export type DiscoveryQuery = components["schemas"]["DiscoveryQuery"];
export type DiscoveryResult = components["schemas"]["DiscoveryResult"];
export type DiscoveryGroup = DiscoveryResult["market"];
export type DiscoveryMember = DiscoveryResult["members"][number];
export type ObservationRecord = components["schemas"]["ObservationRecord"];
export type ObservationSummary = components["schemas"]["ObservationSummary"];
export type ObservationReviewResult =
  components["schemas"]["ObservationReviewResult"];

export type TrendSearchQuery = components["schemas"]["TrendSearchQuery"];
export type TrendSearchResult = components["schemas"]["TrendSearchResult"];
export type TrendSearchRow = components["schemas"]["TrendSearchRow"];
export type TrendComparisonRow = components["schemas"]["TrendComparisonRow"];
export type TrendComparisonSnapshot =
  components["schemas"]["TrendComparisonSnapshot"];
export type TrendSearchComparison =
  components["schemas"]["TrendSearchComparison"];
export type StudyCheck = components["schemas"]["StudyCheck"];
export type TrendSearchEvidence = components["schemas"]["TrendSearchEvidence"];
export type SwingEvidence = NonNullable<TrendSearchEvidence["swings"]>[number];
export type SavedTrendSearch = components["schemas"]["SavedTrendSearch"];
export type StudyQuery = components["schemas"]["StudyQuery"];
export type StudyCondition = components["schemas"]["StudyCondition"];
export type StudyResult = components["schemas"]["StudyResult"];
export type StudySummary = components["schemas"]["StudySummary"];
export type StudyEvent = components["schemas"]["StudyEvent"];
export type StudyMatch = components["schemas"]["StudyMatch"];
export type StudyEvidence = components["schemas"]["StudyEvidence"];
export type StudyEventPage = components["schemas"]["StudyEventPage"];
export type StudyDistribution = components["schemas"]["StudyDistribution"];
export type StudyBar = components["schemas"]["StudyBar"];
export type WorkspaceJob = components["schemas"]["WorkspaceJob"];
export type Candidate = components["schemas"]["Candidate"];
export type CandidateList = components["schemas"]["CandidateList"];
export type FocusSnapshot = components["schemas"]["FocusSnapshot"];
export type Portfolio = components["schemas"]["PortfolioResponse"];
export type SettingsFacts = components["schemas"]["SettingsFactsResponse"];
export type DiscoveryDataPlan = components["schemas"]["DiscoveryDataPlan"];
export type ExperimentRequest = components["schemas"]["ExperimentRequest"];
export type ExperimentResult = components["schemas"]["ExperimentResult"];
export type ExperimentVariant = components["schemas"]["ExperimentVariant"];
export type ExperimentRow = components["schemas"]["ExperimentRow"];
export type ExperimentOutcome = components["schemas"]["ExperimentOutcome"];
export type ExperimentVariantSummary = components["schemas"]["ExperimentVariantSummary"];
export type StockMatch = components["schemas"]["StockMatch"];
export type WatchlistItem = components["schemas"]["WatchlistItem"];
export type ApiMeta = components["schemas"]["ApiMeta"];
export type ResearchProgram = components["schemas"]["ResearchProgram"];
export type ProgramResult = components["schemas"]["ProgramResult"];
export type LocalProgram = components["schemas"]["LocalProgram"];
export type ProgramPlan = components["schemas"]["ProgramPlan"];
export type ProgramRow = ProgramResult["current"][number];
export type ProgramExample = components["schemas"]["ProgramExample"];
export type MatchedSource = components["schemas"]["MatchedSource"];
export type FollowResult = components["schemas"]["FollowResult"];

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public hint?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (sessionToken) headers.set("x-kan-session", sessionToken);
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-Kan-Web", "1");
    if (init.body !== undefined)
      headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers });
  const payload = await response.json().catch(() => null);
  if (response.status === 401) {
    throw new ApiError(401, "session_expired", "本次访问已失效，请从运行 kan 的终端重新打开。");
  }
  if (!response.ok) {
    const detail = payload?.detail ?? payload;
    const validation = Array.isArray(detail)
      ? detail
          .map((item: { msg?: string }) => item.msg)
          .filter(Boolean)
          .join("；")
      : undefined;
    throw new ApiError(
      response.status,
      detail?.code ?? "request_failed",
      validation ||
        detail?.message ||
        (typeof detail === "string"
          ? detail
          : `请求失败（${response.status}）`),
      detail?.hint,
    );
  }
  return payload as T;
}
const body = (value: unknown) => JSON.stringify(value);
const encode = encodeURIComponent;

export const api = {
  programExamples: () => request<ProgramExample[]>("/api/v1/programs/examples"),
  localPrograms: () => request<LocalProgram[]>("/api/v1/programs/local"),
  localProgram: (id: string) => request<ProgramResult>(`/api/v1/programs/local/${encode(id)}`),
  trendProgram: (requestBody: components["schemas"]["TrendProgramRequest"]) =>
    request<ResearchProgram>("/api/v1/programs/from-trend", { method: "POST", body: body(requestBody) }),
  validateProgram: (value: unknown) =>
    request<ResearchProgram>("/api/v1/programs/validate", { method: "POST", body: body(value) }),
  replayProgram: (value: unknown) =>
    request<ProgramResult>("/api/v1/programs/replay", { method: "POST", body: body(value) }),
  freezeProgram: (program: ResearchProgram) =>
    request<ResearchProgram>("/api/v1/programs/freeze", { method: "POST", body: body(program) }),
  planProgram: (program: ResearchProgram) =>
    request<ProgramPlan>("/api/v1/programs/plan", { method: "POST", body: body(program) }),
  runProgram: (value: components["schemas"]["ProgramRequest"]) =>
    request<ProgramResult>("/api/v1/programs/run", { method: "POST", body: body(value) }),
  programSource: (value: components["schemas"]["SavedSource"]) =>
    request<MatchedSource>("/api/v1/programs/source", { method: "POST", body: body(value) }),
  followMatches: (value: components["schemas"]["FollowPayload"]) =>
    request<FollowResult>("/api/v1/programs/follow", { method: "POST", body: body(value) }),
  experimentPrefill: () =>
    request<ExperimentRequest | null>("/api/v1/experiments/prefill"),
  validateExperiment: (value: unknown) =>
    request<ExperimentRequest>("/api/v1/experiments/validate", {
      method: "POST",
      body: body(value),
    }),
  runExperiment: (query: ExperimentRequest) =>
    request<ExperimentResult>("/api/v1/experiments", {
      method: "POST",
      body: body(query),
    }),
  searchStocks: (q: string) =>
    request<StockMatch[]>(`/api/v1/stocks/search?q=${encode(q)}`),
  watchlist: () => request<WatchlistItem[]>("/api/v1/watchlist"),
  addWatchlist: (symbol: string) =>
    request<WatchlistItem[]>("/api/v1/watchlist", {
      method: "POST",
      body: body({ symbol }),
    }),
  removeWatchlist: (symbol: string) =>
    request<WatchlistItem[]>(`/api/v1/watchlist/${encode(symbol)}`, {
      method: "DELETE",
    }),
  observations: () => request<ObservationSummary[]>("/api/v1/observations"),
  observation: (id: string) =>
    request<ObservationRecord>(`/api/v1/observations/${encode(id)}`),
  saveObservation: (value: {
    title: string;
    note: string;
    query: DiscoveryQuery;
    industry: string | null;
    expected_fingerprint: string;
  }) =>
    request<ObservationRecord>("/api/v1/observations", {
      method: "POST",
      body: body(value),
    }),
  updateObservation: (id: string, value: { title: string; note: string }) =>
    request<ObservationRecord>(`/api/v1/observations/${encode(id)}`, {
      method: "PATCH",
      body: body(value),
    }),
  deleteObservation: (id: string) =>
    request<{ deleted: boolean }>(`/api/v1/observations/${encode(id)}`, {
      method: "DELETE",
    }),
  reviewObservation: (id: string, as_of: string | null) =>
    request<ObservationReviewResult>(
      `/api/v1/observations/${encode(id)}/review`,
      { method: "POST", body: body({ as_of }) },
    ),
  discover: (query: DiscoveryQuery) =>
    request<DiscoveryResult>("/api/v1/discovery", {
      method: "POST",
      body: body(query),
    }),
  searchTrends: (query: TrendSearchQuery) =>
    request<TrendSearchResult>("/api/v1/trends/search", {
      method: "POST",
      body: body(query),
    }),
  recheckTrend: (value: unknown) =>
    request<TrendSearchQuery>("/api/v1/trends/recheck", {
      method: "POST",
      body: body(value),
    }),
  syncTrend: (query: TrendSearchQuery) =>
    request<components["schemas"]["TrendSyncResult"]>(
      "/api/v1/trends/sync",
      { method: "POST", body: body(query) },
    ),
  trendEvidence: (query: TrendSearchQuery, symbol: string, at?: string) =>
    request<TrendSearchEvidence>("/api/v1/trends/search/evidence", {
      method: "POST",
      body: body({ query, symbol, at }),
    }),
  savedTrends: () => request<SavedTrendSearch[]>("/api/v1/trends/saved"),
  saveTrend: (title: string, query: TrendSearchQuery) =>
    request<SavedTrendSearch>("/api/v1/trends/saved", {
      method: "POST",
      body: body({ title, query }),
    }),
  deleteSavedTrend: (id: string) =>
    request<{ deleted: boolean }>(`/api/v1/trends/saved/${encode(id)}`, {
      method: "DELETE",
    }),
  studyCatalog: () =>
    request<
      Array<{
        field: StudyCondition["field"];
        label: string;
        unit: string;
        window: boolean;
        secondary?: string;
        definition: string;
      }>
    >("/api/v1/studies/catalog"),
  runStudy: (query: StudyQuery) =>
    request<StudyResult>("/api/v1/studies/run", {
      method: "POST",
      body: body(query),
    }),
  studies: () => request<StudySummary[]>("/api/v1/studies"),
  study: (id: string) => request<StudyResult>(`/api/v1/studies/${encode(id)}`),
  rerunStudy: (id: string, latest = false) =>
    request<StudyResult>(
      `/api/v1/studies/${encode(id)}/rerun?latest=${latest}`,
      { method: "POST" },
    ),
  studyEvents: (run: string, offset = 0, limit = 50) =>
    request<StudyEventPage>(
      `/api/v1/studies/runs/${encode(run)}/events?offset=${offset}&limit=${limit}`,
    ),
  studyEvidence: (run: string, symbol: string, date: string) =>
    request<StudyEvidence>(
      `/api/v1/studies/runs/${encode(run)}/evidence?symbol=${encode(symbol)}&date=${encode(date)}`,
    ),
  refreshStudyData: (query: components["schemas"]["StudyRefreshRequest"]) =>
    request<WorkspaceJob>("/api/v1/studies/refresh", {
      method: "POST",
      body: body(query),
    }),
  jobs: () => request<WorkspaceJob[]>("/api/v1/jobs?limit=30"),
  job: (id: string) => request<WorkspaceJob>(`/api/v1/jobs/${encode(id)}`),
  settings: () => request<SettingsFacts>("/api/v1/settings"),
  updateSettings: (values: { token?: string; endpoint?: string }) =>
    request<SettingsFacts>("/api/v1/settings", {
      method: "PUT",
      body: body(values),
    }),
  discoveryDataPlan: (query: DiscoveryQuery) =>
    request<DiscoveryDataPlan>("/api/v1/discovery/data-plan", {
      method: "POST",
      body: body(query),
    }),
  meta: () => request<ApiMeta>("/api/v1/meta"),
  focus: () => request<FocusSnapshot>("/api/v1/focus"),
  addFocus: (symbol: string) =>
    request<Candidate>("/api/v1/focus", {
      method: "POST",
      body: body({ symbol }),
    }),
  candidateLists: () => request<CandidateList[]>("/api/v1/candidate-lists"),
  updateCandidate: (
    candidate: Candidate,
    updates: Partial<Pick<Candidate, "note" | "status">>,
  ) =>
    request<Candidate>(
      `/api/v1/candidate-lists/${encode(candidate.list_id)}/candidates/${encode(candidate.symbol)}`,
      {
        method: "PUT",
        body: body({
          name: candidate.name,
          status: candidate.status,
          note: candidate.note,
          source_run_id: candidate.source_run_id,
          ...updates,
        }),
      },
    ),
  deleteCandidate: (candidate: Candidate) =>
    request<{ deleted: boolean }>(
      `/api/v1/candidate-lists/${encode(candidate.list_id)}/candidates/${encode(candidate.symbol)}`,
      { method: "DELETE" },
    ),
  portfolio: () => request<Portfolio>("/api/v1/portfolio"),
  updateCash: (cash: number) =>
    request<Portfolio>("/api/v1/portfolio/cash", {
      method: "PUT",
      body: body({ cash }),
    }),
  addPosition: (payload: { code: string; cost: number; shares: number }) =>
    request<Portfolio>("/api/v1/portfolio/positions", {
      method: "POST",
      body: body(payload),
    }),
  deletePosition: (symbol: string) =>
    request<Portfolio>(`/api/v1/portfolio/positions/${encode(symbol)}`, {
      method: "DELETE",
    }),
};
