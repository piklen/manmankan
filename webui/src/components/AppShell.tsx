import {
  BookOpen,
  ChartNoAxesColumnIncreasing,
  Database,
  ListFilter,
  Star,
} from "lucide-react";
import { useEffect } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { StockSearch } from "./StockSearch";

export function AppShell() {
  const { pathname, search } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return (
    <div className="app-shell">
      <a className="skip-link" href={pathname + search + "#main-content"}>
        跳到主要内容
      </a>
      <header className="app-header">
        <div className="app-bar">
          <Link to="/" className="brand" aria-label="慢慢看首页">
            <svg width="33" height="32" viewBox="0 0 33 32" aria-hidden="true">
              <path
                d="m2 25 10-11 7 6L29 7"
                fill="none"
                stroke="currentColor"
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="29" cy="7" r="3.5" fill="currentColor" />
            </svg>
            <strong>慢慢看</strong>
          </Link>
          <nav aria-label="主导航">
            <NavLink to="/" end>
              <ChartNoAxesColumnIncreasing />
              市场观察
            </NavLink>
            <NavLink to="/watchlist">
              <Star />
              我的自选
            </NavLink>
            <NavLink
              to="/explore"
              className={pathname === "/experiments" ? "active" : undefined}
            >
              <ListFilter />
              趋势筛选
            </NavLink>
            <NavLink
              to="/studies"
              className={
                pathname.startsWith("/observations/") ? "active" : undefined
              }
            >
              <BookOpen />
              我的研究
            </NavLink>
            <NavLink to="/data">
              <Database />
              数据
            </NavLink>
          </nav>
          <StockSearch />
        </div>
      </header>
      <main id="main-content">
        <Outlet />
      </main>
      <footer className="app-footer">
        <Link to="/example">查看历史样本</Link> ·
        历史价格不预示未来，不构成投资建议。
      </footer>
    </div>
  );
}
