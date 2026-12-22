import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { fmt, fmtTime, todayLocalISO } from "../lib/format";
import { Async, Btn, Card, SeverityBadge, SourceBadge, Stat, th, td } from "../components/ui";
import { useAction } from "../hooks/useAction";
import type { PoleSummary } from "../types/api";

const COLORS: Record<PoleSummary["health"], string> = { ok: "#10b981", warning: "#f59e0b", critical: "#dc2626", stale: "#94a3b8", no_data: "#475569" };

function CampusMap({ poles, onPick }: { poles: PoleSummary[]; onPick: (uid: string) => void }) {
  const pts = useMemo(() => {
    const geo = poles.filter((p) => p.latitude !== null && p.longitude !== null);
    if (geo.length !== poles.length || geo.length === 0) {
      return poles.map((p, i) => ({ p, x: 12 + (i % 4) * 25, y: 25 + Math.floor(i / 4) * 40 }));   // grid when coordinates are missing
    }
    const lats = geo.map((p) => p.latitude as number), lons = geo.map((p) => p.longitude as number);
    const [la0, la1, lo0, lo1] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
    return poles.map((p) => ({
      p, x: 10 + (lo1 === lo0 ? 0.5 : ((p.longitude as number) - lo0) / (lo1 - lo0)) * 80,
      y: 85 - (la1 === la0 ? 0.5 : ((p.latitude as number) - la0) / (la1 - la0)) * 70,
    }));
  }, [poles]);
  return (
    <svg viewBox="0 0 100 100" role="img" aria-label="Campus map" className="h-80 w-full rounded bg-slate-200 dark:bg-slate-900">
      {pts.map(({ p, x, y }) => (
        <g key={p.uid} transform={`translate(${x} ${y})`} className="cursor-pointer" tabIndex={0} role="button"
          aria-label={`${p.uid} ${p.health}`} onClick={() => onPick(p.uid)} onKeyDown={(e) => { if (e.key === "Enter") onPick(p.uid); }}>
          <title>{`${p.uid} | ${p.zone} | ${p.health} | ${p.connection} | source ${p.data_source}`}</title>
          <circle r="4.5" fill={COLORS[p.health]} stroke={p.connection === "online" ? "#22d3ee" : "#64748b"} strokeWidth="1" />
          {p.open_incidents > 0 && <circle cx="4" cy="-4" r="2.2" fill="#dc2626" stroke="white" strokeWidth="0.4" />}
          <text y="9" textAnchor="middle" fontSize="3" fill="currentColor">{p.uid}</text>
          <text y="12" textAnchor="middle" fontSize="2.2" fill="currentColor">{p.priority !== null ? `P${p.priority}` : ""} {p.data_source === "live_esp32" ? "LIVE" : p.data_source === "virtual_twin" ? "SIM" : p.data_source === "csv_import" ? "CSV" : "SAMPLE"}</text>
        </g>
      ))}
    </svg>
  );
}

export default function FleetCommand() {
  const { source } = useApp();
  const nav = useNavigate();
  const fleet = useQuery({ queryKey: ["fleet", source], queryFn: () => api.fleet(source) });
  const queue = useQuery({ queryKey: ["queue", source], queryFn: () => api.queue(source) });
  const kpis = useQuery({ queryKey: ["kpis", source], queryFn: () => api.kpis(source, 30) });
  const incidents = useQuery({ queryKey: ["incidents", source], queryFn: () => api.incidents(source) });
  const diag = useAction(() => api.runDiagnostics(source), {
    success: (r) => `Diagnostics: ${r.faults_created} new faults, ${r.incidents_created} new incidents`, invalidate: ["incidents", "queue", "fleet"] });
  const energy = useAction(async () => {
    const day = todayLocalISO();
    await Promise.all((fleet.data?.poles ?? []).filter((p) => p.latest).map((p) => api.energyDaily(p.uid, day, source)));
  }, { success: "Today's energy buckets computed", invalidate: ["fleet"] });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold">Fleet Command</h1><SourceBadge source={source} />
        <div className="ml-auto flex gap-2">
          <Btn kind="ghost" busy={energy.isPending} onClick={() => energy.mutate(undefined)}>Compute today&apos;s energy</Btn>
          <Btn busy={diag.isPending} onClick={() => diag.mutate(undefined)}>Run diagnostics</Btn>
        </div>
      </div>
      <Async q={fleet} isEmpty={(f) => f.pole_count === 0} emptyText="No poles yet. Start the simulator (Live Telemetry) or register a device.">
        {(f) => (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Connectivity" value={f.connectivity_pct === null ? "n/a" : `${f.connectivity_pct}%`} hint={`${f.pole_count} poles, online = data in last 5 min`} />
              <Stat label="Generated (latest buckets)" value={fmt(f.total_generated_wh, 0, "Wh")} hint="measured, gap-safe" />
              <Stat label="Consumed (latest buckets)" value={fmt(f.total_consumed_wh, 0, "Wh")} hint="metered LED load only" />
              <Stat label="Open critical incidents" value={f.open_critical_incidents} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Card title="Campus map"><CampusMap poles={f.poles} onPick={(uid) => nav(`/poles?uid=${encodeURIComponent(uid)}`)} /></Card>
              <Card title="Fleet health">
                <table className="w-full"><thead><tr><th className={th}>Pole</th><th className={th}>Zone</th><th className={th}>Health</th><th className={th}>Link</th><th className={th}>Solar</th><th className={th}>Batt V</th></tr></thead>
                  <tbody>{f.poles.map((p) => (
                    <tr key={p.uid} className="cursor-pointer border-t border-slate-200 dark:border-slate-700" onClick={() => nav(`/poles?uid=${encodeURIComponent(p.uid)}`)}>
                      <td className={td}>{p.uid}</td><td className={td}>{p.zone}</td><td className={td}>{p.health}{p.top_severity && <> <SeverityBadge severity={p.top_severity} /></>}</td>
                      <td className={td}>{p.connection}</td><td className={td}>{fmt(p.latest?.solar_w, 1, "W")}</td><td className={td}>{fmt(p.latest?.battery_v, 2, "V")}</td></tr>))}
                  </tbody></table>
                <p className="mt-2 text-xs text-slate-500">{f.energy_note}</p>
              </Card>
            </div>
          </>
        )}
      </Async>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Priority dispatch queue" className="lg:col-span-2">
          <Async q={queue} isEmpty={(d) => d.queue.length === 0} emptyText="No open incidents. Run diagnostics after telemetry has accumulated.">
            {(d) => (
              <table className="w-full"><thead><tr><th className={th}>Score</th><th className={th}>Pole</th><th className={th}>Probable cause</th><th className={th}>Severity</th></tr></thead>
                <tbody>{d.queue.map((i) => (
                  <tr key={i.incident_id} className="border-t border-slate-200 dark:border-slate-700">
                    <td className={td}>{i.priority.score}</td><td className={td}>{i.uid}</td><td className={td}>{i.root_cause_type}</td><td className={td}><SeverityBadge severity={i.severity} /></td></tr>))}
                </tbody></table>)}
          </Async>
        </Card>
        <Card title="O&M KPIs (30 days)">
          <Async q={kpis}>{(k) => (
            <ul className="space-y-1 text-sm">
              <li>Availability: {k.availability === null ? "n/a" : (k.availability * 100).toFixed(2) + "%"}</li>
              <li>MTTR: {k.mttr_hours === null ? "n/a" : fmt(k.mttr_hours, 1, "h")}</li>
              <li>MTBF: {k.mtbf_hours === null ? "n/a" : fmt(k.mtbf_hours, 0, "h")}</li>
              <li>Estimated Wh recoverable: {k.estimated_wh_recoverable === null ? "n/a" : `${k.estimated_wh_recoverable} (estimate)`}</li>
              {Object.values(k.reasons).map((r, i) => <li key={i} className="text-xs text-slate-500">{r}</li>)}
            </ul>)}</Async>
        </Card>
      </div>
      <Card title="Live incident feed">
        <Async q={incidents} isEmpty={(d) => d.length === 0} emptyText="No incidents for this data source.">
          {(d) => <ul className="space-y-1 text-sm">{d.slice(0, 8).map((i) => (
            <li key={i.id}><SeverityBadge severity={i.severity} /> {i.uid}: probable {i.root_cause_type} <span className="text-slate-500">({i.status}, {fmtTime(i.opened_at)})</span></li>))}</ul>}
        </Async>
      </Card>
    </div>
  );
}
