import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, RefreshCw, Star } from "lucide-react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { api, type TrendSearchQuery } from "../api/client";
import { errorMessage, percent } from "../lib/format";
import { Button, Notice } from "./ui";

export function useWatchlist() {
  return useQuery({ queryKey: ["watchlist"], queryFn: api.watchlist });
}

export function useWatchChange() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ symbol, add }: { symbol: string; add: boolean }) =>
      add ? api.addWatchlist(symbol) : api.removeWatchlist(symbol),
    onSuccess: (items) => {
      client.setQueryData(["watchlist"], items);
      void client.invalidateQueries({ queryKey: ["focus"] });
      void client.invalidateQueries({
        predicate: ({ queryKey: [key, params] }) =>
          (key === "discovery" || key === "trend-search") &&
          (params as { universe?: string })?.universe === "personal",
      });
    },
  });
}

export function WatchButton({ symbol }: { symbol: string }) {
  const list = useWatchlist();
  const change = useWatchChange();
  const watched = list.data?.some((item) => item.symbol === symbol) ?? false;
  return (
    <>
      <Button
        variant={watched ? "secondary" : "primary"}
        disabled={!list.data || change.isPending}
        aria-pressed={watched}
        onClick={() => change.mutate({ symbol, add: !watched })}
      >
        <Star size={16} fill={watched ? "currentColor" : "none"} />
        {list.isPending ? "读取自选" : watched ? "移出自选" : "加入自选"}
      </Button>
      {(change.error || list.error) && (
        <Notice error>{errorMessage(change.error || list.error)}</Notice>
      )}
    </>
  );
}

export function Change({ value }: { value?: number | null }) {
  return (
    <span
      className={
        value == null || value === 0
          ? ""
          : value > 0
            ? "value-up"
            : "value-down"
      }
    >
      {value != null && value > 0 ? "+" : ""}
      {percent(value, 2)}
    </span>
  );
}

export function useQuotes(codes: string[]) {
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const date = params.get("date") || null;
  const query: TrendSearchQuery = {
    universe: "codes",
    codes,
    as_of: date,
    conditions: [],
    exclude_st: false,
    swing_reversal_pct: 5,
  };
  const quotes = useQuery({
    queryKey: ["trend-search", query],
    queryFn: () => api.searchTrends(query),
    enabled: codes.length > 0,
    retry: false,
  });
  const setDate = (day: string) => {
    const next = new URLSearchParams(params);
    if (day) next.set("date", day);
    else next.delete("date");
    setParams(next);
  };
  const data = quotes.data;
  const localDate = data?.common_data_date;
  const controls = (
    <div className="quote-controls">
      <label>
        <CalendarDays size={16} />
        截至
        <input
          type="date"
          aria-label="行情截止日期"
          value={date ?? data?.as_of ?? ""}
          onChange={(e) => setDate(e.target.value)}
        />
      </label>
      {date && (
        <Button variant="ghost" onClick={() => setDate("")}>
          最近收盘
        </Button>
      )}
      <Link
        className="button button--secondary"
        to="/data"
        state={{
          quoteCodes: codes,
          returnTo: location.pathname + location.search,
        }}
      >
        <RefreshCw size={15} />
        更新日线
      </Link>
    </div>
  );
  const status = quotes.error ? (
    <Notice error>{errorMessage(quotes.error)}</Notice>
  ) : data && localDate && localDate !== data.as_of ? (
    <Notice>
      {data.as_of} 有 {data.coverage.missing} 只资料不足。
      <Button variant="secondary" onClick={() => setDate(localDate)}>
        查看本地数据日 {localDate}
      </Button>
    </Notice>
  ) : null;
  return { quotes, query, controls, status };
}
