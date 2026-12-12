import { Link, Route, Routes } from "react-router-dom";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { AppShell } from "./components/AppShell";
import { StudyPage, SavedStudyPage } from "./pages/StudyPage";
import { StudiesPage } from "./pages/StudiesPage";
import { ProgramPage } from "./pages/ProgramPage";
import { FollowPage } from "./pages/FollowPage";
import { TrendScreenerPage } from "./pages/TrendScreenerPage";
import { WatchlistPage } from "./pages/WatchlistPage";
import { StockPage } from "./pages/StockPage";
import { DataPage } from "./pages/DataPage";
import { DiscoveryPage } from "./pages/DiscoveryPage";
import { ObservationPage } from "./pages/ObservationPage";

import { HistoricalExample } from "./pages/HistoricalExample";

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DiscoveryPage />} />
        <Route path="example" element={<HistoricalExample />} />
        <Route path="experiments" element={<ExperimentsPage />} />
        <Route path="explore" element={<TrendScreenerPage />} />
        <Route path="studies/new" element={<StudyPage key="new" />} />
        <Route path="studies" element={<StudiesPage />} />
        <Route path="studies/program" element={<ProgramPage />} />
        <Route path="studies/follow" element={<FollowPage />} />
        <Route path="studies/:studyId" element={<SavedStudyPage />} />
        <Route
          path="observations/:observationId"
          element={<ObservationPage />}
        />
        <Route path="watchlist" element={<WatchlistPage />} />
        <Route path="stock/:symbol" element={<StockPage />} />
        <Route path="data" element={<DataPage />} />
        <Route
          path="*"
          element={
            <div className="standalone-empty">
              <h1>这个页面不存在</h1>
              <Link to="/">返回市场观察</Link>
            </div>
          }
        />
      </Route>
    </Routes>
  );
}
