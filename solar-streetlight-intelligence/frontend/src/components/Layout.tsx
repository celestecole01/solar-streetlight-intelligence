import { ReactNode, useEffect, useRef } from "react";
import { NavLink } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Moon, Sun, Wifi, WifiOff, Search } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { DATA_SOURCES, DataSource } from "../types/api";
import { NAV } from "./nav";
import { SourceBadge } from "./ui";
import type { SseStatus } from "../hooks/useSSE";

const WARN: Partial<Record<DataSource, string>> = {
  virtual_twin: "Showing SIMULATED Digital Twin data. These are not physical measurements.",
  sample_fixture: "Showing SYNTHETIC sample-fixture data. These are not physical measurements.",
  csv_import: "Showing IMPORTED CSV data. Origin is not independently verified.",
};

export function Layout({ children, sse, sseCount }: { children: ReactNode; sse: SseStatus; sseCount: number }) {
  const { source, setSource, dark, toggleDark, toasts, dismiss } = useApp();
  const qc = useQueryClient();
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 15000, retry: 0 });
  const sim = useQuery({ queryKey: ["sim"], queryFn: api.simStatus, refetchInterval: 5000, retry: 0 });

  // Live events refresh derived server state; one refresh per ~30 events instead of polling the same resources.
  const lastBucket = useRef(0);
  useEffect(() => {
    const bucket = Math.floor(sseCount / 30);
    if (bucket !== lastBucket.current) {
      lastBucket.current = bucket;
      if (bucket > 0) qc.invalidateQueries({ queryKey: ["fleet"] });
    }
  }, [sseCount, qc]);

  const backendOk = health.data?.status === "ok";
  return (
    <div className="flex min-h-screen">
      <aside className="w-56 shrink-0 bg-slate-900 p-3 text-slate-200">
        <div className="mb-4 text-lg font-bold text-amber-400">SSI</div>
        <nav aria-label="Workspaces" className="flex flex-col gap-1">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}
              className={({ isActive }) => `rounded px-2 py-1 text-sm ${isActive ? "bg-amber-500 text-slate-900" : "hover:bg-slate-700"}`}>{n.label}</NavLink>
          ))}
        </nav>
        <p className="mt-6 flex items-center gap-1 text-xs text-slate-400"><Search size={12} />Ctrl+K command palette</p>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center gap-3 border-b border-slate-300 bg-white px-4 py-2 dark:border-slate-700 dark:bg-slate-800">
          <span className={`flex items-center gap-1 text-sm ${backendOk ? "text-emerald-600" : "text-red-500"}`}>
            {backendOk ? <Wifi size={14} /> : <WifiOff size={14} />}Backend {backendOk ? `v${health.data?.version}` : health.isLoading ? "checking…" : "unreachable"}
          </span>
          <span className={`text-sm ${sse === "connected" ? "text-emerald-600" : "text-amber-600"}`}>Live stream: {sse}</span>
          <span className="text-sm">Simulator: {sim.data?.running ? `running ${sim.data.speed}x` : "stopped"}</span>
          <div className="ml-auto flex items-center gap-2">
            <label className="text-xs" htmlFor="src">Data source</label>
            <select id="src" value={source} onChange={(e) => setSource(e.target.value as DataSource)}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-900">
              {DATA_SOURCES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
            <SourceBadge source={source} />
            <button aria-label="Toggle theme" onClick={toggleDark} className="rounded p-1 hover:bg-slate-200 dark:hover:bg-slate-700">{dark ? <Sun size={16} /> : <Moon size={16} />}</button>
          </div>
        </header>
        {WARN[source] && <div role="note" className="bg-violet-100 px-4 py-1 text-sm text-violet-900 dark:bg-violet-950 dark:text-violet-200">{WARN[source]}</div>}
        <main className="flex-1 p-4">{children}</main>
      </div>
      <div aria-live="polite" className="fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} role={t.kind === "error" ? "alert" : "status"}
            className={`rounded border p-2 text-sm shadow ${t.kind === "error" ? "border-red-400 bg-red-50 text-red-900" : t.kind === "success" ? "border-emerald-400 bg-emerald-50 text-emerald-900" : "border-slate-300 bg-white text-slate-900"}`}>
            <button className="float-right ml-2" aria-label="Dismiss" onClick={() => dismiss(t.id)}>×</button>{t.text}
          </div>
        ))}
      </div>
    </div>
  );
}
