import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  api,
  type DiscoveryQuery,
  type SettingsFacts,
  type StudyQuery,
} from "../api/client";
import { Button, Empty, Loading, Notice } from "../components/ui";
import { errorMessage, shortDate } from "../lib/format";
import { parseCodes } from "../lib/study";

const JOB_LABELS: Record<string, string> = {
  queued: "等待中",
  running: "运行中",
  succeeded: "完成",
  partial: "部分完成",
  failed: "失败",
  interrupted: "中断",
};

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
        首次获取完整 A 股名单、下载缺失截面时需要可用的 TuShare
        来源。已有本地行情可直接研究。填写你已有的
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
  const fromQuotes = location.state?.quoteCodes as string[] | undefined;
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
  const [scope, setScope] = useState<
    StudyQuery["universe"] | "missing_sessions"
  >(recovery?.discoveryQuery.universe ?? "codes");
  const [codes, setCodes] = useState(
    (recovery?.discoveryQuery.codes ?? fromQuotes ?? []).join(","),
  );
  const [days, setDays] = useState(fromQuotes ? "180" : "360");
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
      client.setQueryData(["jobs"], (items: typeof jobs.data) => [
        job,
        ...(items ?? []).filter((item) => item.job_id !== job.job_id),
      ]);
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
  const updating = refreshStatus === "queued" || refreshStatus === "running";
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
          <h1>行情数据</h1>
          <p>更新日线、管理行情来源，或查看任务进度。</p>
        </div>
        <Link to="/example" className="button button--secondary">
          试用历史样本
        </Link>
      </header>
      {fromQuotes && (
        <Link className="discovery-text-link" to={location.state.returnTo}>
          {refreshStatus === "succeeded" || refreshStatus === "partial"
            ? "行情已更新，返回查看"
            : "返回行情页"}
        </Link>
      )}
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
            <Link to="/" state={{ discoveryQuery: recovery.discoveryQuery }}>
              返回原观察
            </Link>
          )}
        </section>
      ) : null}
      {settings.isPending ? (
        <Loading>读取连接状态</Loading>
      ) : settings.data?.tushare_configured ? (
        <details className="data-connection">
          <summary>行情来源已配置 · 查看或修改连接</summary>
          <ConnectionTool settings={settings.data} />
        </details>
      ) : (
        <ConnectionTool settings={settings.data} />
      )}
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
            {settings.isPending ? "读取中" : settings.data?.tushare_configured ? (
              "已配置"
            ) : (
              "未配置"
            )}{" "}
            · 当前只提供已完成的日线，不提供分钟行情。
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
              onChange={(event) => setScope(event.target.value as typeof scope)}
            >
              <option value="codes">指定股票代码</option>
              <option value="personal">我的个人池</option>
              <option value="all">当前 A 股股票池</option>
              <option value="missing_sessions">补齐全市场缺失的交易日</option>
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
          {(recovery ? plan.data?.refresh.universe : scope) ===
            "missing_sessions" && (
            <label>
              行情截止日
              <input
                type="date"
                value={recovery ? (plan.data?.refresh.as_of ?? "") : asOf}
                readOnly={Boolean(recovery)}
                onChange={(event) => setAsOf(event.target.value)}
              />
              <small>
                留空使用最近完整交易日。已有日线直接复用。连接可用时也会同步上市名单与行业资料。
              </small>
            </label>
          )}
          <label>
            获取日数
            <input
              type="number"
              min={
                (recovery ? plan.data?.refresh.universe : scope) ===
                "missing_sessions"
                  ? 1
                  : 2
              }
              max="1500"
              value={recovery ? (plan.data?.refresh.days ?? "") : days}
              readOnly={Boolean(recovery)}
              onChange={(event) => setDays(event.target.value)}
              required
            />
          </label>
          <Button
            type="submit"
            disabled={!canRefresh || refresh.isPending || updating}
          >
            <RefreshCw size={15} />
            {refresh.isPending
              ? "正在创建任务"
              : updating
                ? "正在更新…"
                : "更新日线"}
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
            {updating ? "正在更新，下方可查看进度。" : "请在下方核对更新结果。"}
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
                  {job.error ? <p className="text-error">{job.error}</p> : null}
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
    </div>
  );
}
