import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { Change, useQuotes, WatchButton } from "../components/Quotes";
import { StudyChart } from "../components/StudyChart";
import { Button, Empty, Loading, Notice } from "../components/ui";
import { errorMessage, number, percent } from "../lib/format";
import "../styles/stocks.css";

export function StockPage() {
  const { symbol } = useParams();
  if (!symbol || !/^\d{6}$/.test(symbol))
    return (
      <Empty title="请输入 6 位股票代码">
        <Link to="/">返回市场观察</Link>
      </Empty>
    );
  return <Stock key={symbol} symbol={symbol} />;
}

function Stock({ symbol }: { symbol: string }) {
  const { quotes, query, controls, status } = useQuotes([symbol]);
  const result = quotes.data;
  const matched = result?.rows[0];
  const evidence = useQuery({
    queryKey: ["trend-evidence", query, symbol, result?.as_of],
    queryFn: () =>
      api.trendEvidence({ ...query, as_of: result!.as_of }, symbol),
    enabled: !!matched,
    retry: false,
  });
  const data = evidence.data;
  const row = data?.row ?? matched;
  const name = row?.name ?? result?.missing_rows[0]?.name;
  const segment = row?.current_segment;
  return (
    <article className="stock-page">
      <header className="stock-heading">
        <div>
          <h1>{name || symbol}</h1>
          {name && name !== symbol && <span>{symbol}</span>}
          <span>{row?.industry}</span>
        </div>
        <WatchButton symbol={symbol} />
      </header>
      <div className="quote-toolbar">
        {controls}
        <Link
          to="/explore"
          className="discovery-text-link"
          state={{
            discoveryQuery: { ...query, as_of: result?.as_of ?? query.as_of },
          }}
        >
          带入趋势筛选 <ArrowRight size={15} />
        </Link>
      </div>
      {status}
      {quotes.isPending ? (
        <Loading>读取个股日线</Loading>
      ) : !row ? (
        result && (
          <Empty title={result.missing_rows[0]?.reason || "没有可用的日线"}>
            <p>可以更换截止日，或更新这只股票的日线。</p>
          </Empty>
        )
      ) : (
        <>
          <div className="quote-strip">
            <div>
              <span>收盘 · {row.date}</span>
              <strong>{number(row.close)}</strong>
            </div>
            <div>
              <span>当日涨跌</span>
              <strong>
                <Change value={row.change_pct} />
              </strong>
            </div>
            {[5, 20, 60].map((days) => (
              <div key={days}>
                <span>{days} 日涨跌</span>
                <strong>
                  <Change value={row.returns[days]} />
                </strong>
              </div>
            ))}
          </div>
          {evidence.isPending ? (
            <Loading>读取价格与成交量</Loading>
          ) : evidence.error ? (
            <Notice error>
              {errorMessage(evidence.error)}{" "}
              <Button
                variant="secondary"
                onClick={() => void evidence.refetch()}
              >
                重试
              </Button>
            </Notice>
          ) : (
            data && (
              <StudyChart
                key={data.as_of}
                tone="light"
                context="market"
                evidence={{
                  run_id: "stock",
                  symbol,
                  name: row.name,
                  event_date: data.as_of,
                  source: row.source,
                  bars: data.bars,
                  conditions: [],
                  outcome: null,
                  warnings: data.warnings,
                }}
              />
            )
          )}
          <section className="stock-positions">
            <h2>收盘在区间中的位置</h2>
            <p>
              0% 为区间最低价，100% 为最高价。缺少完整窗口或没有价差时显示“—”。
            </p>
            <div>
              {[30, 60, 180].map((days) => (
                <div key={days}>
                  <span>近 {days} 日</span>
                  <b>{percent(row.positions[days])}</b>
                  {row.positions[days] != null && (
                    <meter
                      value={row.positions[days]}
                      min={0}
                      max={100}
                      aria-label={days + " 日位置"}
                    />
                  )}
                </div>
              ))}
            </div>
            {segment && (
              <p>
                截至 {row.date}，
                {segment.direction === "flat" ? (
                  "收盘较上一交易日持平"
                ) : (
                  <>
                    {segment.direction === "up" ? "连续收涨" : "连续收跌"}{" "}
                    {segment.bound === "at_least" && "至少 "}
                    {segment.days} 个交易日
                  </>
                )}
                。
              </p>
            )}
            <p>
              来源 {row.source}{" "}
              {row.price_basis_date && " · 复权基准日 " + row.price_basis_date}
              {row.gap_dates.length > 0 &&
                " · 缺失 " + row.gap_dates.length + " 个交易日"}
            </p>
          </section>
        </>
      )}
    </article>
  );
}
