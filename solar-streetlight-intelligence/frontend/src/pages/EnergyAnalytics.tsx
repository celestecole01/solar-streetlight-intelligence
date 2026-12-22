import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { useAction } from "../hooks/useAction";
import { fmt, todayLocalISO } from "../lib/format";
import { Async, Btn, Card, Empty, input, SourceBadge, Stat, th, td } from "../components/ui";
import type { Energy, Plan } from "../types/api";

export default function EnergyAnalytics() {
  const { source } = useApp();
  const fleet = useQuery({ queryKey: ["fleet", source], queryFn: () => api.fleet(source) });
  const [uid, setUid] = useState("");
  const [day, setDay] = useState(todayLocalISO());
  const [energy, setEnergy] = useState<Energy | null>(null);
  useEffect(() => { if (!uid && fleet.data?.poles.length) setUid(fleet.data.poles[0].uid); }, [fleet.data, uid]);
  useEffect(() => { setEnergy(null); }, [uid, day, source]);
  const compute = useAction(() => api.energyDaily(uid, day, source), { success: "Energy bucket computed and stored", invalidate: ["fleet", "peers"], onDone: (e) => setEnergy(e) });
  const peers = useQuery({ queryKey: ["peers", source, day], queryFn: () => api.peers(source, day) });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="text-xl font-semibold">Energy Analytics and Dimming Optimizer</h1><SourceBadge source={source} />
        <label className="ml-auto text-xs">Pole<select aria-label="Pole" className={input} value={uid} onChange={(e) => setUid(e.target.value)}>{(fleet.data?.poles ?? []).map((p) => <option key={p.uid}>{p.uid}</option>)}</select></label>
        <label className="text-xs">Day (local)<input aria-label="Day" className={input} type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        <Btn busy={compute.isPending} disabled={!uid || !day} onClick={() => compute.mutate(undefined)}>Compute daily energy</Btn>
      </div>
      {!energy ? <Empty>Choose a pole and day, then compute. Results are gap-safe: missing telemetry is never interpolated.</Empty> : (
        <Card title={`Daily energy ${energy.uid} ${energy.date}`} actions={<span className="text-xs">calc {energy.calculation_version}, {energy.verification_status}</span>}>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Generated" value={fmt(energy.generated_wh, 1, "Wh")} />
            <Stat label="Consumed (metered LED)" value={fmt(energy.consumed_wh, 1, "Wh")} />
            <Stat label="Net balance" value={fmt(energy.net_balance_wh, 1, "Wh")} />
            <Stat label="Data coverage" value={fmt(energy.data_coverage_pct, 1, "%")} />
            <Stat label="Clear-sky estimate" value={fmt(energy.expected_wh_clear_sky_estimate, 1, "Wh")} hint="estimate, not measured irradiance" />
            <Stat label="Performance ratio" value={energy.performance_ratio === null ? "not computed" : fmt(energy.performance_ratio, 2)} hint="needs measured irradiance" />
            <Stat label="Weather-normalized indicator" value={energy.evidence?.weather_normalized_ratio === undefined ? "n/a" : fmt(energy.evidence.weather_normalized_ratio, 2)}
              hint={energy.evidence?.weather_normalized_ratio === undefined ? "needs cached Open-Meteo data and real or CSV source" : "ESTIMATE vs Open-Meteo GHI (horizontal, modelled); low confidence"} />
            <Stat label="Charge hours" value={fmt(energy.charge_hours, 1, "h")} />
            <Stat label="LED runtime" value={fmt(energy.runtime_hours, 1, "h")} />
          </div>
          <ul className="mt-2 list-disc pl-5 text-xs text-slate-600 dark:text-slate-300">{energy.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </Card>
      )}
      <WeatherPanel />
      <Card title={`Peer comparison on ${day} (stored buckets only)`}>
        <Async q={peers} isEmpty={(d) => d.results.length === 0} emptyText="No stored energy buckets for this day and source. Compute buckets for several poles first.">
          {(d) => (
            <table className="w-full"><thead><tr><th className={th}>Pole</th><th className={th}>Wh per rated W</th><th className={th}>Peer median</th><th className={th}>Residual</th><th className={th}>Status</th></tr></thead>
              <tbody>{d.results.map((r) => (
                <tr key={r.uid} className="border-t border-slate-200 dark:border-slate-700"><td className={td}>{r.uid}</td><td className={td}>{fmt(r.normalized_yield_wh_per_w, 3)}</td>
                  <td className={td}>{fmt(r.peer_median, 3)}</td><td className={td}>{r.residual_pct === null ? "n/a" : `${r.residual_pct}%`}</td><td className={td}>{r.status} ({r.peers_used} peers)</td></tr>))}
              </tbody></table>)}
        </Async>
        <p className="mt-2 text-xs text-slate-500">Peer comparison cannot identify a damaged panel; it only flags a deviation from compatible poles.</p>
      </Card>
      {uid && <Optimizer uid={uid} />}
    </div>
  );
}

function Optimizer({ uid }: { uid: string }) {
  const [soc, setSoc] = useState("60");
  const [reserve, setReserve] = useState("20");
  const [minPwm, setMinPwm] = useState("10");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { setPlan(null); setConfirm(false); }, [uid]);
  const make = useAction(() => api.plan({ uid, soc_assumed_pct: Number(soc), reserve_fraction: Number(reserve) / 100, min_pwm: Number(minPwm) }),
    { success: "Schedule optimized", onDone: (p) => { setPlan(p); setConfirm(false); } });
  const apply = useAction(() => api.applyPlan(uid, plan!.slots), { success: (s) => `Pushed to Device Shadow as version ${s.version}`, invalidate: ["shadow", "devices"], onDone: () => setConfirm(false) });
  return (
    <Card title={`Adaptive dimming optimizer - ${uid}`}>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <label className="text-xs">Assumed battery charge (%) - operator input<input className={input} type="number" min="0" max="100" value={soc} onChange={(e) => setSoc(e.target.value)} /></label>
        <label className="text-xs">Reserve (%)<input className={input} type="number" min="0" max="95" value={reserve} onChange={(e) => setReserve(e.target.value)} /></label>
        <label className="text-xs">Minimum PWM (%)<input className={input} type="number" min="0" max="100" value={minPwm} onChange={(e) => setMinPwm(e.target.value)} /></label>
        <div className="flex items-end"><Btn busy={make.isPending} onClick={() => make.mutate(undefined)}>Optimize schedule</Btn></div>
      </div>
      {plan && (
        <div className="mt-3 space-y-2">
          <table className="w-full"><thead><tr><th className={th}>Slot (local hour)</th><th className={th}>Current</th><th className={th}>Optimized PWM</th></tr></thead>
            <tbody>{plan.slots.map((s, i) => <tr key={i} className="border-t border-slate-200 dark:border-slate-700"><td className={td}>{s.start_h}:00 - {s.end_h}:00</td><td className={td}>{plan.current_schedule ? "scheduled" : "100% (default)"}</td><td className={td}>{s.pwm_pct}%</td></tr>)}</tbody></table>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Current energy" value={fmt(plan.current_energy_wh, 1, "Wh")} />
            <Stat label="Optimized energy" value={fmt(plan.estimated_energy_wh, 1, "Wh")} />
            <Stat label="Improvement (estimate)" value={fmt(plan.improvement_wh, 1, "Wh")} />
            <Stat label="Estimated autonomy" value={fmt(plan.estimated_autonomy_hours, 1, "h")} />
            <Stat label="Blackout risk" value={plan.blackout_risk} hint={`confidence ${plan.confidence}`} />
          </div>
          <ul className="list-disc pl-5 text-xs text-slate-600 dark:text-slate-300">{[plan.assumption_note, ...plan.assumptions].map((a, i) => <li key={i}>{a}</li>)}</ul>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />I confirm pushing this schedule to {uid} as a versioned shadow update</label>
          <Btn busy={apply.isPending} disabled={!confirm} onClick={() => apply.mutate(undefined)}>Apply to Device Shadow</Btn>
        </div>)}
    </Card>
  );
}

function WeatherPanel() {
  const q = useQuery({ queryKey: ["weather"], queryFn: api.weatherStatus });
  const [last, setLast] = useState<string>("");
  const sync = useAction((force: boolean) => api.weatherSync(force), {
    invalidate: ["weather"],
    onDone: (r) => setLast(r.results.map((x) => `${x.zone}: ${x.status}${x.error ? ` (${x.error.message})` : ""}`).join("; ")),
    success: (r) => (r.results.every((x) => x.status === "synced" || x.status === "cached") ? "Weather data is up to date" : "Weather sync finished with issues (see details)"),
  });
  return (
    <Card title="Weather data (Open-Meteo, optional)" actions={<><Btn kind="ghost" busy={sync.isPending} onClick={() => sync.mutate(false)}>Sync if stale</Btn><Btn busy={sync.isPending} onClick={() => sync.mutate(true)}>Force sync</Btn></>}>
      <Async q={q} isEmpty={(d) => d.zones.length === 0} emptyText="No poles with coordinates, so there is nothing to look up.">
        {(d) => (
          <div className="space-y-2 text-sm">
            {!d.enabled && <p className="text-amber-600">Weather sync is disabled on the server. All analytics still work without it.</p>}
            <table className="w-full"><thead><tr><th className={th}>Zone</th><th className={th}>Cached hours</th><th className={th}>Last success</th><th className={th}>State</th></tr></thead>
              <tbody>{d.zones.map((z) => (
                <tr key={z.zone} className="border-t border-slate-200 dark:border-slate-700"><td className={td}>{z.zone}</td><td className={td}>{z.hours_cached}</td>
                  <td className={td}>{z.last_success ? `${new Date(z.last_success).toLocaleString()}${z.stale ? " (stale)" : ""}` : "never"}</td>
                  <td className={td}>{z.last_status}{z.last_error ? `: ${z.last_error.message}` : ""}</td></tr>))}</tbody></table>
            {last && <p className="text-xs">{last}</p>}
            <p className="text-xs text-slate-500">{d.note} {d.attribution}</p>
          </div>)}
      </Async>
    </Card>
  );
}
