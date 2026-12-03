import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import {
  api,
  type Candidate,
  type DiscoveryQuery,
  type SettingsFacts,
  type StudyQuery,
} from "../api/client";
import { Button, Empty, Loading, Notice } from "../components/ui";
import { errorMessage, number, shortDate } from "../lib/format";
import { parseCodes } from "../lib/study";

const STATUS_LABELS: Record<Candidate["status"], string> = {
  research: "研究中",
  watch: "持续观察",
  selected: "用户已保留",
  rejected: "已排除",
};
const JOB_LABELS: Record<string, string> = {
  queued: "等待中",
  running: "运行中",
  succeeded: "完成",
  partial: "部分完成",
  failed: "失败",
  interrupted: "中断",
};

function NotesTool() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["candidate-lists"],
    queryFn: api.candidateLists,
  });
  const [selected, setSelected] = useState<Candidate | null>(null);
  const [note, setNote] = useState("");
  const [search, setSearch] = useState("");
  const save = useMutation({
    mutationFn: () => api.updateCandidate(selected!, { note }),
    onSuccess: (candidate) => {
      setSelected(candidate);
      void client.invalidateQueries({ queryKey: ["candidate-lists"] });
    },
  });
  const remove = useMutation({
    mutationFn: (candidate: Candidate) => api.deleteCandidate(candidate),
    onSuccess: () => {
      setSelected(null);
      void client.invalidateQueries({ queryKey: ["candidate-lists"] });
      void client.invalidateQueries({ queryKey: ["focus"] });
      void client.invalidateQueries({ queryKey: ["trend-search"] });
      void client.invalidateQueries({ queryKey: ["discovery"] });
    },
  });
  const items = (query.data ?? [])
    .flatMap((list) =>
      (list.candidates ?? []).map((candidate) => ({
        candidate,
        listName: list.name,
      })),
    )
    .filter(({ candidate }) =>
      `${candidate.name} ${candidate.symbol} ${candidate.note}`.includes(
        search.trim(),
      ),
    );
  return (
    <section>
      <h2>个人对象与原有笔记</h2>
      <p className="muted">
        已有笔记保留在原列表中。此处管理对象，不产生股票建议。
      </p>
      <label className="search-field">
        <Search size={16} />
        <input
          aria-label="搜索个人笔记"
          placeholder="搜索名称、代码或笔记"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </label>
      {query.isLoading ? (
        <Loading />
      ) : query.error ? (
        <Notice error>{errorMessage(query.error)}</Notice>
      ) : (
        <div className="notes-tool">
          <div className="notes-list">
            {items.map(({ candidate, listName }) => (
              <button
                className={
                  selected?.symbol === candidate.symbol &&
                  selected.list_id === candidate.list_id
                    ? "active"
                    : ""
                }
                type="button"
                key={`${candidate.list_id}-${candidate.symbol}`}
                onClick={() => {
                  if (
                    selected &&
                    note !== selected.note &&
                    !window.confirm("当前笔记尚未保存，放弃这次修改？")
                  )
                    return;
                  setSelected(candidate);
                  setNote(candidate.note);
                  save.reset();
                }}
              >
                <strong>
                  {candidate.name || candidate.symbol}
                  <small>{candidate.symbol}</small>
                </strong>
                <span>
                  {listName} · {STATUS_LABELS[candidate.status]}
                </span>
                <p>{candidate.note || "暂无笔记"}</p>
              </button>
            ))}
            {!items.length ? (
              <p className="muted">暂无匹配的个人笔记。</p>
            ) : null}
          </div>
          {selected ? (
            <form
              className="note-editor"
              onSubmit={(event) => {
                event.preventDefault();
                save.mutate();
              }}
            >
              <h3>
                {selected.name} · {selected.symbol}
              </h3>
              <label>
                观察笔记
                <textarea
                  value={note}
                  maxLength={2000}
                  rows={8}
                  onChange={(event) => setNote(event.target.value)}
                />
              </label>
              <div className="button-row">
                <Button
                  type="submit"
                  disabled={save.isPending || note === selected.note}
                >
                  保存笔记
                </Button>
                <Button
                  type="button"
                  variant="danger"
                  onClick={() => {
                    if (
                      window.confirm(
                        `从这个研究列表中移除 ${selected.symbol}？`,
                      )
                    )
                      remove.mutate(selected);
                  }}
                  disabled={remove.isPending}
                >
                  <Trash2 size={14} />
                  移出列表
                </Button>
              </div>
              {save.isSuccess ? <Notice>笔记已保存。</Notice> : null}
              {save.error || remove.error ? (
                <Notice error>
                  {errorMessage(save.error || remove.error)}
                </Notice>
              ) : null}
            </form>
          ) : (
            <div className="note-editor muted">
              选择对象查看或修改原有笔记。
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function PersonalTool() {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const query = useQuery({ queryKey: ["focus"], queryFn: api.focus });
  const add = useMutation({
    mutationFn: () => api.addFocus(code),
    onSuccess: () => {
      setCode("");
      void client.invalidateQueries({ queryKey: ["focus"] });
      void client.invalidateQueries({ queryKey: ["trend-search"] });
      void client.invalidateQueries({ queryKey: ["discovery"] });
      void client.invalidateQueries({ queryKey: ["candidate-lists"] });
    },
  });
  return (
    <>
      <section className="data-section">
        <h2>个人股票池</h2>
        <p className="muted">
          汇集你的自选、持仓与未排除研究对象。只把你明确添加的股票纳入研究范围。
        </p>
        <form
          className="inline-form"
          onSubmit={(event) => {
            event.preventDefault();
            add.mutate();
          }}
        >
          <label>
            添加股票
            <input
              aria-label="添加个人池股票代码"
              inputMode="numeric"
              pattern="[0-9]{6}"
              maxLength={6}
              value={code}
              onChange={(event) => setCode(event.target.value)}
              placeholder="6 位代码"
              required
            />
          </label>
          <Button type="submit" disabled={add.isPending}>
            <Plus size={16} />
            添加
          </Button>
        </form>
        {add.error ? (
          <Notice error>{errorMessage(add.error)}</Notice>
        ) : add.isSuccess ? (
          <Notice>已添加到个人池。</Notice>
        ) : null}
        {query.isLoading ? (
          <Loading />
        ) : query.error ? (
          <Notice error>{errorMessage(query.error)}</Notice>
        ) : (
          <p className="pool-summary">
            <strong>{query.data?.total ?? 0}</strong> 个个人对象
            <span> · 行情覆盖在市场观察中核对</span>
          </p>
        )}
      </section>
      <section className="data-section">
        <NotesTool />
      </section>
    </>
  );
}

function HoldingsTool() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["portfolio"], queryFn: api.portfolio });
  const [cash, setCash] = useState("");
  const [position, setPosition] = useState({ code: "", cost: "", shares: "" });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["portfolio"] });
    void client.invalidateQueries({ queryKey: ["focus"] });
    void client.invalidateQueries({ queryKey: ["trend-search"] });
    void client.invalidateQueries({ queryKey: ["discovery"] });
  };
  const saveCash = useMutation({
    mutationFn: () => api.updateCash(Number(cash)),
    onSuccess: () => {
      setCash("");
      refresh();
    },
  });
  const savePosition = useMutation({
    mutationFn: () =>
      api.addPosition({
        code: position.code,
        cost: Number(position.cost),
        shares: Number(position.shares),
      }),
    onSuccess: () => {
      setPosition({ code: "", cost: "", shares: "" });
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: api.deletePosition,
    onSuccess: refresh,
  });
  return (
    <section className="data-section">
      <h2>本地持仓账本</h2>
      <p className="muted">
        保留你录入的成本、数量和现金；只计算账户事实，不连接券商。
      </p>
      {query.isLoading ? (
        <Loading />
      ) : query.error ? (
        <Notice error>{errorMessage(query.error)}</Notice>
      ) : (
        <>
          <div className="account-facts">
            <span>
              现金 <strong>{number(query.data?.account.cash)}</strong>
            </span>
            <span>
              持仓市值{" "}
              <strong>{number(query.data?.account.total_market_value)}</strong>
            </span>
            <span>
              总资产 <strong>{number(query.data?.account.total_assets)}</strong>
            </span>
            <small>行情日 {query.data?.data_cutoff ?? "未知"}</small>
          </div>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>股票</th>
                  <th>数量</th>
                  <th>成本</th>
                  <th>缓存价格</th>
                  <th>市值</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {query.data?.rows?.map((row) => (
                  <tr key={row.code}>
                    <td>
                      <strong>{row.name}</strong>
                      <small>{row.code}</small>
                    </td>
                    <td>{number(row.shares, 0)}</td>
                    <td>{number(row.cost)}</td>
                    <td>{number(row.price)}</td>
                    <td>{number(row.market_value)}</td>
                    <td>
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`删除 ${row.code} 持仓`}
                        onClick={() => {
                          if (
                            window.confirm(`删除 ${row.code} 的本地持仓记录？`)
                          )
                            remove.mutate(row.code);
                        }}
                      >
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {query.data?.error ? <Notice error>{query.data.error}</Notice> : null}
        </>
      )}
      <div className="data-form-columns">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            savePosition.mutate();
          }}
        >
          <h3>录入或更新持仓</h3>
          <label>
            股票代码
            <input
              pattern="[0-9]{6}"
              required
              maxLength={6}
              value={position.code}
              onChange={(event) =>
                setPosition({ ...position, code: event.target.value })
              }
            />
          </label>
          <div className="field-row">
            <label>
              持仓成本
              <input
                type="number"
                min="0.0001"
                step="0.0001"
                required
                value={position.cost}
                onChange={(event) =>
                  setPosition({ ...position, cost: event.target.value })
                }
              />
            </label>
            <label>
              持股数量
              <input
                type="number"
                min="1"
                step="1"
                required
                value={position.shares}
                onChange={(event) =>
                  setPosition({ ...position, shares: event.target.value })
                }
              />
            </label>
          </div>
          <Button disabled={savePosition.isPending} type="submit">
            保存持仓
          </Button>
          {savePosition.error ? (
            <Notice error>{errorMessage(savePosition.error)}</Notice>
          ) : savePosition.isSuccess ? (
            <Notice>持仓已保存。</Notice>
          ) : null}
        </form>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            saveCash.mutate();
          }}
        >
          <h3>账户现金</h3>
          <label>
            可用现金
            <input
              type="number"
              min="0"
              step="0.01"
              required
              value={cash}
              onChange={(event) => setCash(event.target.value)}
            />
          </label>
          <Button type="submit" disabled={saveCash.isPending}>
            保存现金
          </Button>
          {saveCash.error ? (
            <Notice error>{errorMessage(saveCash.error)}</Notice>
          ) : saveCash.isSuccess ? (
            <Notice>现金已保存。</Notice>
          ) : null}
        </form>
      </div>
      {remove.error ? (
        <Notice error>{errorMessage(remove.error)}</Notice>
      ) : null}
    </section>
  );
}

function ConnectionTool({ settings }: { settings?: SettingsFacts }) {
  const client = useQueryClient();
  const [token, setToken] = useState("");
  const [endpoint, setEndpoint] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api.updateSettings({
        token: token || undefined,
        endpoint: endpoint || undefined,
      }),
    onSuccess: (facts) => {
      setToken("");
      setEndpoint("");
      client.setQueryData(["settings"], facts);
      void client.invalidateQueries({ queryKey: ["discovery-data-plan"] });
    },
  });
  return (
    <section className="data-section">
      <h2>连接行情来源</h2>
      <p className="muted">
        首次获取完整 A 股名单、下载缺失截面时需要可用的 TuShare 来源。已有本地行情可直接研究。填写你已有的
        token，保存后再更新日线；默认连接官方服务。
      </p>
      <p>
        {settings?.tushare_configured
          ? `已配置 ${settings.tushare_masked ?? ""}`
          : "尚未配置 token"}{" "}
        · 当前服务 {settings?.tushare_endpoint_domain ?? "api.tushare.pro"}
      </p>
      <form
        className="data-refresh-form"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <label>
          TuShare token（留空保留）
          <input
            type="password"
            autoComplete="off"
            value={token}
            onChange={(event) => {
              setToken(event.target.value);
              save.reset();
            }}
            disabled={settings?.tushare_token_source === "environment"}
            placeholder="只在你提交时保存到本机"
          />
        </label>
        <label>
          服务地址（可选）
          <input
            type="url"
            value={endpoint}
            onChange={(event) => {
              setEndpoint(event.target.value);
              save.reset();
            }}
            disabled={settings?.tushare_endpoint_source === "environment"}
            placeholder="留空保留当前；首次为官方服务"
          />
        </label>
        <Button
          type="submit"
          disabled={save.isPending || (!token.trim() && !endpoint.trim())}
        >
          保存连接配置
        </Button>
      </form>
      {settings?.tushare_token_source === "environment" ||
      settings?.tushare_endpoint_source === "environment" ? (
        <Notice>
          启动环境中的{" "}
          {settings.tushare_token_source === "environment"
            ? "TUSHARE_TOKEN "
            : ""}
          {settings.tushare_endpoint_source === "environment"
            ? "TUSHARE_ENDPOINT "
            : ""}
          优先生效。请在启动环境修改并重启；网页不会覆盖这些字段。
        </Notice>
      ) : null}
      {save.error ? (
        <Notice error>{errorMessage(save.error)}</Notice>
      ) : save.isSuccess ? (
        <Notice>
          已保存填写的配置，未填写的字段保持原样。下一步更新日线；是否有数据权限以实际更新结果为准。
        </Notice>
      ) : null}
      <p className="muted">
        还没有 token：可在{" "}
        <a href="https://tushare.pro/" target="_blank" rel="noreferrer">
          TuShare 官网
        </a>
        了解账号与数据权限；也可使用你已获授权的兼容服务。页面不回显完整 token。
      </p>
    </section>
  );
}

type DataRecovery = {
  returnTo: string;
  discoveryQuery: DiscoveryQuery;
  jobId?: string;
};

export function DataPage() {
  const client = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const [recovery, setRecovery] = useState<DataRecovery | null>(() =>
    location.state?.discoveryQuery ? location.state : null,
  );
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "market";
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: api.jobs,
    refetchInterval: (query) =>
      query.state.data?.some((job) =>
        ["queued", "running"].includes(job.status),
      )
        ? 1500
        : false,
  });
  const [scope, setScope] = useState<StudyQuery["universe"] | "missing_sessions">(
    recovery?.discoveryQuery.universe ?? "codes",
  );
  const [codes, setCodes] = useState(
    (recovery?.discoveryQuery.codes ?? []).join(","),
  );
  const [days, setDays] = useState("360");
  const [asOf, setAsOf] = useState("");
  const plan = useQuery({
    queryKey: ["discovery-data-plan", recovery?.discoveryQuery],
    queryFn: () => api.discoveryDataPlan(recovery!.discoveryQuery),
    enabled: Boolean(recovery),
    retry: false,
  });
  const refresh = useMutation({
    mutationFn: () =>
      api.refreshStudyData(
        recovery
          ? { ...plan.data!.refresh, codes: plan.data!.refresh.codes ?? [] }
          : {
              universe: scope,
              codes: scope === "codes" ? parseCodes(codes) : [],
              days: Number(days),
              ...(scope === "missing_sessions" && asOf ? { as_of: asOf } : {}),
            },
      ),
    onSuccess: (job) => {
      void jobs.refetch();
      if (recovery) {
        const updated = { ...recovery, jobId: job.job_id };
        setRecovery(updated);
        void navigate(
          { pathname: "/data", search: location.search },
          { replace: true, state: updated },
        );
      }
    },
  });
  const refreshStatus = jobs.data?.find(
    (job) => job.job_id === (refresh.data?.job_id ?? recovery?.jobId),
  )?.status;
  useEffect(() => {
    if (refreshStatus && !["queued", "running"].includes(refreshStatus)) {
      void client.invalidateQueries({ queryKey: ["trend-search"] });
      void client.invalidateQueries({ queryKey: ["discovery"] });
      void client.invalidateQueries({ queryKey: ["trend-evidence"] });
      void client.invalidateQueries({ queryKey: ["settings"] });
    }
  }, [refreshStatus, client]);
  const needsConnection =
    (recovery ? (plan.data?.refresh.universe ?? scope) : scope) === "all";
  const canRefresh =
    (recovery
      ? Boolean(plan.data) && !plan.isFetching
      : scope !== "codes" ||
        (parseCodes(codes).length > 0 &&
          parseCodes(codes).every((code) => /^\d{6}$/.test(code)))) &&
    (!needsConnection || Boolean(settings.data?.tushare_configured));
  return (
    <div className="data-page">
      <header className="page-heading">
        <div>
          <h1>数据与个人资料</h1>
          <p>配置行情、准备日线，或管理本机的个人资料。</p>
        </div>
      </header>
      <nav className="page-tabs" aria-label="数据工具">
        <button
          className={tab === "market" ? "active" : ""}
          onClick={() => setParams({}, { state: recovery })}
        >
          行情与任务
        </button>
        <button
          className={tab === "personal" ? "active" : ""}
          onClick={() => setParams({ tab: "personal" }, { state: recovery })}
        >
          个人池与笔记
        </button>
        <button
          className={tab === "holdings" ? "active" : ""}
          onClick={() => setParams({ tab: "holdings" }, { state: recovery })}
        >
          持仓账本
        </button>
      </nav>
      {tab === "personal" ? (
        <PersonalTool />
      ) : tab === "holdings" ? (
        <HoldingsTool />
      ) : (
        <>
          {recovery ? (
            <section className="data-section">
              <h2>为这次观察准备数据</h2>
              <p>
                {recovery.discoveryQuery.universe === "all"
                  ? "全市场"
                  : recovery.discoveryQuery.universe === "personal"
                    ? "个人范围"
                    : `指定 ${recovery.discoveryQuery.codes?.length ?? 0} 只股票`}{" "}
                · 两期各 {recovery.discoveryQuery.window} 个交易日 · 截至{" "}
                {recovery.discoveryQuery.as_of ?? "最近完整收盘"}
                {recovery.discoveryQuery.industries?.length
                  ? ` · ${recovery.discoveryQuery.industries.join("、")}`
                  : ""}
              </p>
              {plan.isLoading ? (
                <Loading>正在计算本次需要覆盖的日期</Loading>
              ) : plan.error ? (
                <Notice error>
                  {errorMessage(plan.error)}{" "}
                  <Button variant="ghost" onClick={() => void plan.refetch()}>
                    重新核对
                  </Button>
                </Notice>
              ) : (
                <p className="muted">{plan.data?.message}</p>
              )}
              {refreshStatus === "succeeded" || refreshStatus === "partial" ? (
                <Notice>
                  {refreshStatus === "partial"
                    ? "部分行情已更新，回到观察核对剩余缺口。"
                    : "行情已更新。"}{" "}
                  <Link
                    className="button button--primary"
                    to="/"
                    state={{
                      discoveryQuery: recovery.discoveryQuery,
                      refreshDiscovery: true,
                    }}
                  >
                    回到原观察并重新计算
                  </Link>
                </Notice>
              ) : (
                <Link
                  to="/"
                  state={{ discoveryQuery: recovery.discoveryQuery }}
                >
                  返回原观察
                </Link>
              )}
            </section>
          ) : null}
          {settings.data?.tushare_configured ? (
            <details className="data-connection"><summary>行情来源已配置 · 查看或修改连接</summary>
              <ConnectionTool settings={settings.data} />
            </details>
          ) : <ConnectionTool settings={settings.data} />}
          <section className="data-section">
            <div className="section-heading">
              <h2>
                <Database size={18} />
                日线数据
              </h2>
              <span>{settings.data?.kline_cache_files ?? "—"} 份本地缓存</span>
            </div>
            {settings.error ? (
              <Notice error>{errorMessage(settings.error)}</Notice>
            ) : (
              <p className="muted">
                TuShare{" "}
                {settings.data?.tushare_configured ? "已配置" : "未配置"} ·
                当前只提供已完成的日线，不提供分钟行情。
              </p>
            )}
            <form
              className="data-refresh-form"
              onSubmit={(event) => {
                event.preventDefault();
                refresh.mutate();
              }}
            >
              <label>
                更新范围
                <select
                  value={recovery ? (plan.data?.refresh.universe ?? scope) : scope}
                  disabled={Boolean(recovery)}
                  onChange={(event) =>
                    setScope(event.target.value as typeof scope)
                  }
                >
                  <option value="codes">指定股票代码</option>
                  <option value="personal">我的个人池</option>
                  <option value="all">当前 A 股股票池</option>
                  <option value="missing_sessions">仅补全市场缺失的交易日</option>
                </select>
              </label>
              {scope === "codes" ? (
                <label>
                  股票代码
                  <input
                    value={codes}
                    readOnly={Boolean(recovery)}
                    onChange={(event) => setCodes(event.target.value)}
                    placeholder="填写代码，用逗号分隔"
                    required
                  />
                </label>
              ) : null}
              {(recovery ? plan.data?.refresh.universe : scope) === "missing_sessions" && (
                <label>行情截止日
                  <input type="date" value={recovery ? (plan.data?.refresh.as_of ?? "") : asOf}
                    readOnly={Boolean(recovery)} onChange={(event) => setAsOf(event.target.value)} />
                  <small>留空使用最近完整交易日。直接复用已有截面，仅下载缺日时需要数据连接。</small>
                </label>
              )}
              <label>
                获取日数
                <input
                  type="number"
                  min={(recovery ? plan.data?.refresh.universe : scope) === "missing_sessions" ? 1 : 2}
                  max="1500"
                  value={recovery ? (plan.data?.refresh.days ?? "") : days}
                  readOnly={Boolean(recovery)}
                  onChange={(event) => setDays(event.target.value)}
                  required
                />
              </label>
              <Button type="submit" disabled={!canRefresh || refresh.isPending}>
                <RefreshCw size={15} />
                {refresh.isPending ? "正在创建任务" : "更新日线"}
              </Button>
            </form>
            {needsConnection && !settings.data?.tushare_configured ? (
              <Notice>
                请先在上方保存可用的行情来源，完整市场名单需要该连接。
              </Notice>
            ) : null}
            {refresh.error ? (
              <Notice error>{errorMessage(refresh.error)}</Notice>
            ) : refresh.isSuccess ? (
              <Notice>
                更新任务已创建。下方会显示进度与实际失败原因；完成后可回到原观察核对。
              </Notice>
            ) : null}
          </section>
          <section className="data-section">
            <h2>更新任务</h2>
            {jobs.isLoading ? (
              <Loading />
            ) : jobs.error ? (
              <Notice error>{errorMessage(jobs.error)}</Notice>
            ) : jobs.data?.length ? (
              <div className="job-list">
                {jobs.data.map((job) => (
                  <article key={job.job_id}>
                    <span className={`job-state job-state--${job.status}`}>
                      {JOB_LABELS[job.status] ?? job.status}
                    </span>
                    <div>
                      <strong>{job.message || "行情更新"}</strong>
                      <p>
                        {job.progress} / {job.total || "—"} ·{" "}
                        {shortDate(job.updated_at)}
                      </p>
                      {job.error ? (
                        <p className="text-error">{job.error}</p>
                      ) : null}
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <Empty title="还没有更新任务">
                <p>选择明确的股票范围后再更新，不会自动抓取全市场。</p>
              </Empty>
            )}
          </section>
        </>
      )}
    </div>
  );
}
