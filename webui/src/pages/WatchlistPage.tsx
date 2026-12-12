import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus, Search, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type Candidate } from "../api/client";
import { Button, Empty, Loading, Notice } from "../components/ui";
import { errorMessage, number, percent } from "../lib/format";
import {
  useQuotes,
  useWatchlist,
  useWatchChange,
  Change,
} from "../components/Quotes";
import "../styles/stocks.css";

const STATUS_LABELS: Record<Candidate["status"], string> = {
  research: "研究中",
  watch: "持续观察",
  selected: "用户已保留",
  rejected: "已排除",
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
      <h2>研究笔记</h2>
      <p className="muted">选择一只研究对象，记录或修改你的想法。</p>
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
            添加研究对象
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
          <Notice>已添加研究对象，可在下方写笔记。</Notice>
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
                  <th>当日盈亏</th>
                  <th>累计盈亏</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {query.data?.rows?.map((row) => (
                  <tr key={row.code}>
                    <td>
                      <Link to={`/stock/${row.code}`}>
                        <strong>{row.name}</strong>
                      </Link>
                      <small>{row.code}</small>
                    </td>
                    <td>{number(row.shares, 0)}</td>
                    <td>{number(row.cost)}</td>
                    <td>{number(row.price)}</td>
                    <td>{number(row.market_value)}</td>
                    <td>{number(row.daily_pnl)}</td>
                    <td>
                      {number(row.total_pnl)}{" "}
                      <small>{percent(row.total_pnl_pct)}</small>
                    </td>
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
          {query.data?.notes?.map((note) => (
            <p key={note} className="muted">
              {note}
            </p>
          ))}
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

export function WatchlistPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "";
  return (
    <div className="data-page watch-page">
      <header className="page-heading">
        <h1>我的自选</h1>
        <Button
          onClick={() =>
            document
              .querySelector<HTMLInputElement>(".stock-search input")
              ?.focus()
          }
        >
          <Plus size={16} />
          搜索股票
        </Button>
      </header>
      <nav className="page-tabs" aria-label="个人资料">
        {[
          ["", "自选行情"],
          ["personal", "个人池与笔记"],
          ["holdings", "持仓账本"],
        ].map(([id, label]) => (
          <button
            key={id}
            className={id === tab ? "active" : ""}
            onClick={() => setParams(id ? { tab: id } : {})}
          >
            {label}
          </button>
        ))}
      </nav>
      {tab === "personal" ? (
        <PersonalTool />
      ) : tab === "holdings" ? (
        <HoldingsTool />
      ) : (
        <WatchQuotes />
      )}
    </div>
  );
}

function WatchQuotes() {
  const list = useWatchlist();
  const change = useWatchChange();
  const items = list.data ?? [];
  const codes = items.map((item) => item.symbol);
  const { quotes, controls, status, query } = useQuotes(codes);
  if (list.isPending) return <Loading>读取自选</Loading>;
  if (list.error) return <Notice error>{errorMessage(list.error)}</Notice>;
  if (!items.length)
    return (
      <Empty title="还没有自选股票">
        <p>在顶部输入名称或 6 位代码，打开个股后点“加入自选”。</p>
        <Link className="discovery-text-link" to="/">
          去看市场 <ArrowRight size={14} />
        </Link>
      </Empty>
    );
  const result = quotes.data;
  const byCode = new Map(result?.rows.map((row) => [row.symbol, row]));
  const missing = new Map(
    result?.missing_rows.map((row) => [row.symbol, row.reason]),
  );
  return (
    <>
      <div className="quote-toolbar">
        {controls}
        <Link
          className="discovery-text-link"
          to="/"
          state={{
            discoveryQuery: {
              universe: "codes",
              codes,
              industries: [],
              window: 20,
              as_of: result?.as_of ?? query.as_of,
            },
          }}
        >
          观察这 {items.length} 只股票 <ArrowRight size={15} />
        </Link>
      </div>
      {status}
      {change.error && <Notice error>{errorMessage(change.error)}</Notice>}
      {quotes.isPending && <Loading>读取自选行情</Loading>}
      <div className="table-scroll watch-table">
        <table>
          <thead>
            <tr>
              <th>股票</th>
              <th>收盘</th>
              <th>当日涨跌</th>
              <th>5 日</th>
              <th>20 日</th>
              <th>60 日</th>
              <th>行业</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const row = byCode.get(item.symbol);
              return (
                <tr key={item.symbol}>
                  <td>
                    <Link
                      to={
                        "/stock/" +
                        item.symbol +
                        (result?.as_of ? "?date=" + result.as_of : "")
                      }
                    >
                      <strong>{item.name || item.symbol}</strong>
                      <small>{item.symbol}</small>
                    </Link>
                  </td>
                  {row ? (
                    <>
                      <td>{number(row.close)}</td>
                      <td>
                        <Change value={row.change_pct} />
                      </td>
                      {[5, 20, 60].map((days) => (
                        <td key={days}>
                          <Change value={row.returns[days]} />
                        </td>
                      ))}
                    </>
                  ) : (
                    <td colSpan={5} className="muted">
                      {missing.get(item.symbol) ?? "—"}
                    </td>
                  )}
                  <td>{item.industry ?? row?.industry ?? "—"}</td>
                  <td>
                    <button
                      className="icon-button"
                      aria-label={"移出自选 " + item.symbol}
                      title="移出自选"
                      disabled={change.isPending}
                      onClick={() => {
                        if (window.confirm("将 " + item.name + " 移出自选？"))
                          change.mutate({ symbol: item.symbol, add: false });
                      }}
                    >
                      <X size={16} />
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted">
        仅显示自选名单，持仓和研究对象可在个人池中一起观察。区间数据不足时显示“—”。
      </p>
    </>
  );
}
