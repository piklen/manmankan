import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import type {
  StudyCondition,
  TrendSearchQuery,
  TrendSearchRow,
} from "../api/client";
import { number, percent } from "../lib/format";
import { conditionLabel, ENUM_VALUES, fieldValue } from "../lib/study";
import { PriceSparkline, segmentLabel } from "./TrendStockDetail";

export type RowOrder = {
  key: string;
  direction: "ascending" | "descending";
} | null;

function sortValue(row: TrendSearchRow, key: string) {
  if (key === "close" || key === "change_pct") return row[key];
  if (key === "segment") return row.current_segment?.return_pct;
  return row.values[key];
}

export function orderedMatches(rows: TrendSearchRow[], order: RowOrder) {
  return [...rows].sort((a, b) => {
    if (order) {
      const first = sortValue(a, order.key);
      const second = sortValue(b, order.key);
      if (first == null && second != null) return 1;
      if (second == null && first != null) return -1;
      if (first != null && second != null && first !== second)
        return order.direction === "ascending"
          ? first - second
          : second - first;
    }
    return a.symbol.localeCompare(b.symbol);
  });
}

export function TrendMatches({
  rows,
  conditions,
  columns,
  selected,
  onSelect,
  order,
  onOrder,
}: {
  rows: TrendSearchRow[];
  conditions: StudyCondition[];
  columns: TrendSearchQuery["columns"];
  selected: string | null;
  onSelect: (symbol: string) => void;
  order: RowOrder;
  onOrder: (order: RowOrder) => void;
}) {
  const metrics = new Map(
    [...(columns ?? []), ...conditions].map((condition) => [
      condition.window
        ? `${condition.field}.${condition.window}`
        : condition.field,
      condition,
    ]),
  );
  const heading = (key: string, label: string) => {
    const direction = order?.key === key ? order.direction : undefined;
    const Icon =
      direction === "ascending"
        ? ArrowUp
        : direction === "descending"
          ? ArrowDown
          : ArrowUpDown;
    return (
      <th key={key} aria-sort={direction}>
        <button
          type="button"
          onClick={() =>
            onOrder(
              direction === "ascending"
                ? null
                : { key, direction: direction ? "ascending" : "descending" },
            )
          }
        >
          {label}
          <Icon size={13} aria-hidden="true" />
        </button>
      </th>
    );
  };
  return (
    <div className="table-scroll">
      <table className="trend-result-table trend-matches">
        <thead>
          <tr>
            <th>股票</th>
            {[...metrics].map(([key, condition]) =>
              ENUM_VALUES[condition.field] ? (
                <th key={key}>{conditionLabel(condition)}</th>
              ) : (
                heading(key, conditionLabel(condition))
              ),
            )}
            {heading("close", "收盘价")}
            {!metrics.has("change_pct") && heading("change_pct", "当日涨跌幅")}
            <th>当前连续段</th>
            {heading("segment", "连续段累计涨跌幅")}
            <th>近20日走势</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.symbol}
              className={selected === row.symbol ? "selected" : ""}
              onClick={() => onSelect(row.symbol)}
            >
              <td>
                <button
                  type="button"
                  id={`trend-stock-${row.symbol}`}
                  className="stock-button"
                  aria-label={`查看 ${row.name} ${row.symbol}`}
                >
                  <strong>{row.name}</strong>
                  <small>
                    {row.symbol}
                    {row.industry && <span> · {row.industry}</span>}
                  </small>
                </button>
              </td>
              {[...metrics].map(([key, condition]) => (
                <td key={key} className="metric-actual">
                  {row.lower_bounds.includes(key) ? "≥ " : ""}
                  {fieldValue(
                    condition.field,
                    row.values[key],
                    "value" in condition && typeof condition.value === "number"
                      ? condition.value
                      : undefined,
                  )}
                </td>
              ))}
              <td>{number(row.close)}</td>
              {!metrics.has("change_pct") && (
                <td
                  className={
                    !row.change_pct
                      ? ""
                      : row.change_pct > 0
                        ? "value-up"
                        : "value-down"
                  }
                >
                  {percent(row.change_pct, 2)}
                </td>
              )}
              <td>{segmentLabel(row)}</td>
              <td
                title={
                  row.current_segment
                    ? `从 ${row.current_segment.base_date} 收盘起算`
                    : undefined
                }
              >
                {row.current_segment?.bound === "at_least" && "已知段 "}
                {percent(row.current_segment?.return_pct, 2)}
              </td>
              <td>
                <PriceSparkline points={row.sparkline} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
