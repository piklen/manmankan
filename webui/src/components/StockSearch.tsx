import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { errorMessage } from "../lib/format";

export function StockSearch() {
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const location = useLocation();
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const value = text.trim();
  const exact = /^\d{6}$/.test(value);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(value), 140);
    return () => clearTimeout(timer);
  }, [value]);
  useEffect(() => {
    setOpen(false);
    setText("");
    setIndex(0);
    input.current?.blur();
  }, [location.key]);
  useEffect(() => {
    const focusSearch = (e: KeyboardEvent) => {
      if (
        e.key !== "/" ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        e.isComposing ||
        (e.target instanceof HTMLElement &&
          (e.target.isContentEditable ||
            e.target.closest("input,textarea,select")))
      )
        return;
      e.preventDefault();
      input.current?.focus();
      input.current?.select();
    };
    document.addEventListener("keydown", focusSearch);
    return () => document.removeEventListener("keydown", focusSearch);
  }, []);
  const matching = value === term && !!term;
  const results = useQuery({
    queryKey: ["stock-search", term],
    queryFn: () => api.searchStocks(term),
    enabled: open && matching,
    retry: false,
  });
  const choices = matching ? (results.data ?? []) : [];
  const rows =
    exact && !choices.some((item) => item.symbol === value)
      ? [{ symbol: value, name: "按代码查看", industry: null }, ...choices]
      : choices;
  const show = open && !!value;
  const select = (symbol: string) => navigate("/stock/" + symbol);
  return (
    <div
      className="stock-search"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <Search size={18} aria-hidden="true" />
      <input
        ref={input}
        maxLength={80}
        aria-label="搜索股票"
        placeholder="搜索名称或代码"
        role="combobox"
        autoComplete="off"
        aria-autocomplete="list"
        aria-expanded={show}
        aria-controls={show ? "stock-results" : undefined}
        aria-activedescendant={
          show && rows[index] ? "stock-option-" + index : undefined
        }
        value={text}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setIndex(0);
          setOpen(true);
        }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Escape") {
            setOpen(false);
            input.current?.blur();
          }
          if (["ArrowUp", "ArrowDown"].includes(event.key) && rows.length) {
            event.preventDefault();
            setOpen(true);
            const next =
              (index + (event.key === "ArrowDown" ? 1 : -1) + rows.length) %
              rows.length;
            setIndex(next);
            document
              .getElementById("stock-option-" + next)
              ?.scrollIntoView({ block: "nearest" });
          }
          if (event.key === "Enter" && rows[index]) {
            event.preventDefault();
            void select(rows[index].symbol);
          }
        }}
      />
      {text ? (
        <button
          type="button"
          aria-label="清空股票搜索"
          onClick={() => {
            setText("");
            input.current?.focus();
          }}
        >
          <X size={16} />
        </button>
      ) : (
        <kbd>/</kbd>
      )}
      {show && (
        <div
          className="stock-menu"
          id="stock-results"
          role="listbox"
          aria-label="股票搜索结果"
        >
          {rows.map((stock, i) => (
            <button
              type="button"
              key={stock.symbol}
              role="option"
              tabIndex={-1}
              id={"stock-option-" + i}
              aria-selected={i === index}
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setIndex(i)}
              onClick={() => void select(stock.symbol)}
            >
              <strong>{stock.name}</strong>
              <span>{stock.symbol}</span>
              <small>{stock.industry}</small>
              <ArrowRight size={15} />
            </button>
          ))}
          {!rows.length && (
            <p>
              {!matching || results.isPending
                ? "正在查找…"
                : results.error
                  ? errorMessage(results.error)
                  : "本地没有匹配的名称，试试输入 6 位股票代码。"}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
