import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppProvider, useApp } from "./context/AppContext";
import { LiveCtx } from "./context/LiveContext";
import { useSSE } from "./hooks/useSSE";
import { Layout } from "./components/Layout";
import { CommandPalette } from "./components/CommandPalette";
import { ErrorBoundary } from "./components/ui";
import FleetCommand from "./pages/FleetCommand";
import PoleExplorer from "./pages/PoleExplorer";
import LiveTelemetry from "./pages/LiveTelemetry";
import EnergyAnalytics from "./pages/EnergyAnalytics";
import IncidentsRules from "./pages/IncidentsRules";
import Maintenance from "./pages/Maintenance";
import HardwareLab from "./pages/HardwareLab";
import ReportsOps from "./pages/ReportsOps";

function Shell() {
  const { source } = useApp();
  const live = useSSE(source);
  return (
    <LiveCtx.Provider value={live}>
      <Layout sse={live.status} sseCount={live.count}>
        <ErrorBoundary>
          <Routes>
            <Route path="/" element={<FleetCommand />} />
            <Route path="/poles" element={<PoleExplorer />} />
            <Route path="/live" element={<LiveTelemetry />} />
            <Route path="/energy" element={<EnergyAnalytics />} />
            <Route path="/incidents" element={<IncidentsRules />} />
            <Route path="/maintenance" element={<Maintenance />} />
            <Route path="/lab" element={<HardwareLab />} />
            <Route path="/ops" element={<ReportsOps />} />
            <Route path="*" element={<p className="p-4">Page not found.</p>} />
          </Routes>
        </ErrorBoundary>
      </Layout>
      <CommandPalette />
    </LiveCtx.Provider>
  );
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Shell />
      </BrowserRouter>
    </AppProvider>
  );
}
