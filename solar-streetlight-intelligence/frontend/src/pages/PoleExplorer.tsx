import { FormEvent, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { fmtTime } from "../lib/format";
import { Async, Btn, Card, JsonView, input, SourceBadge } from "../components/ui";
import { useAction } from "../hooks/useAction";

export default function PoleExplorer() {
  const { source } = useApp();
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState("");
  const uid = params.get("uid") ?? "";
  const devices = useQuery({ queryKey: ["devices"], queryFn: api.devices });
  const fleet = useQuery({ queryKey: ["fleet", source], queryFn: () => api.fleet(source) });
  const list = useMemo(() => (devices.data ?? []).filter((d) => `${d.uid} ${d.zone_name} ${d.display_name}`.toLowerCase().includes(filter.toLowerCase())), [devices.data, filter]);
  const summary = fleet.data?.poles.find((p) => p.uid === uid);

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Poles" className="lg:col-span-1">
        <input aria-label="Search poles" className={`${input} mb-2`} placeholder="Search by id, zone or name" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <Async q={devices} isEmpty={(d) => d.length === 0} emptyText="No devices registered.">
          {() => list.length === 0 ? <p className="p-2 text-sm text-slate-500">No poles match.</p> : (
            <ul>{list.map((d) => (
              <li key={d.uid}><button onClick={() => setParams({ uid: d.uid })}
                className={`w-full rounded px-2 py-1 text-left text-sm ${d.uid === uid ? "bg-amber-500 text-slate-900" : "hover:bg-slate-200 dark:hover:bg-slate-700"}`}>
                {d.uid} <span className="text-xs opacity-70">{d.zone_name}</span></button></li>))}</ul>)}
        </Async>
      </Card>
      <div className="space-y-4 lg:col-span-2">
        {!uid ? <Card><p className="text-sm text-slate-500">Select a pole to see its configuration, shadow and status.</p></Card> : (
          <>
            <Details uid={uid} summaryText={summary ? `${summary.health} / ${summary.connection}` : "n/a"} source={source} />
            <ShadowPanel uid={uid} />
            <MaintenancePanel uid={uid} until={summary?.maintenance_until ?? null} />
          </>
        )}
      </div>
    </div>
  );
}

function Details({ uid, summaryText, source }: { uid: string; summaryText: string; source: Parameters<typeof SourceBadge>[0]["source"] }) {
  const devices = useQuery({ queryKey: ["devices"], queryFn: api.devices });
  const status = useQuery({ queryKey: ["device-status", uid], queryFn: () => api.deviceStatus(uid) });
  const d = devices.data?.find((x) => x.uid === uid);
  return (
    <Card title={`${uid} details`} actions={<SourceBadge source={source} />}>
      {d && <dl className="grid grid-cols-2 gap-1 text-sm md:grid-cols-3">
        <div><dt className="text-xs text-slate-500">Zone</dt><dd>{d.zone_name}</dd></div>
        <div><dt className="text-xs text-slate-500">Panel rated</dt><dd>{d.panel_rated_w} W</dd></div>
        <div><dt className="text-xs text-slate-500">Battery</dt><dd>{d.battery_chemistry}</dd></div>
        <div><dt className="text-xs text-slate-500">Health / link ({source})</dt><dd>{summaryText}</dd></div>
        <div><dt className="text-xs text-slate-500">Shadow version</dt><dd>{d.shadow_version}</dd></div>
        <div><dt className="text-xs text-slate-500">Status</dt><dd>{d.status}</dd></div>
      </dl>}
      <Async q={status}>{(s) => (
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">Link: {s.connection_state}; last seen {fmtTime(s.last_seen_at)}; packets {s.packets_received} received, {s.packets_duplicate} duplicate, {s.packets_dropped} dropped.</p>)}
      </Async>
    </Card>
  );
}

function ShadowPanel({ uid }: { uid: string }) {
  const shadow = useQuery({ queryKey: ["shadow", uid], queryFn: () => api.shadow(uid) });
  const [interval, setIntervalSec] = useState("");
  const [maxPwm, setMaxPwm] = useState("");
  const [cutoff, setCutoff] = useState("");
  useEffect(() => { setIntervalSec(""); setMaxPwm(""); setCutoff(""); }, [uid]);
  const apply = useAction((patch: Record<string, number>) => api.putDesired(uid, patch), {
    success: (s) => `Desired configuration saved as version ${s.version}; waiting for device acknowledgement`, invalidate: ["shadow", "devices"] });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const patch: Record<string, number> = {};
    if (interval !== "") patch.telemetry_interval_sec = Number(interval);
    if (maxPwm !== "") patch.led_max_pwm_pct = Number(maxPwm);
    if (cutoff !== "") patch.low_battery_cutoff_v = Number(cutoff);
    if (Object.keys(patch).length) apply.mutate(patch);
  };
  return (
    <Card title="Device Shadow">
      <Async q={shadow}>{(s) => (
        <div className="space-y-3">
          <p className="text-sm">Version {s.version} - {s.in_sync ? "device in sync" : "waiting for device acknowledgement"} {s.reported_version !== null && `(device acknowledged v${s.reported_version})`}</p>
          <div className="grid gap-2 md:grid-cols-3">
            <div><h3 className="text-xs font-semibold">Desired</h3><JsonView data={s.desired} /></div>
            <div><h3 className="text-xs font-semibold">Reported</h3><JsonView data={s.reported} /></div>
            <div><h3 className="text-xs font-semibold">Delta</h3><JsonView data={s.delta} /></div>
          </div>
          <form onSubmit={submit} className="grid gap-2 md:grid-cols-4">
            <label className="text-xs">Telemetry interval (5-3600 s)<input className={input} type="number" value={interval} onChange={(e) => setIntervalSec(e.target.value)} /></label>
            <label className="text-xs">Max LED PWM (0-100 %)<input className={input} type="number" value={maxPwm} onChange={(e) => setMaxPwm(e.target.value)} /></label>
            <label className="text-xs">Low battery cutoff (9-14 V)<input className={input} type="number" step="0.1" value={cutoff} onChange={(e) => setCutoff(e.target.value)} /></label>
            <div className="flex items-end"><Btn type="submit" busy={apply.isPending} disabled={!interval && !maxPwm && !cutoff}>Apply (validated + audited)</Btn></div>
          </form>
          {apply.isError && <p role="alert" className="text-sm text-red-600">The server rejected this configuration; see the notification for the reason.</p>}
          <p className="text-xs text-slate-500">Local ESP32 safety rules always take precedence over remote configuration.</p>
        </div>)}
      </Async>
    </Card>
  );
}

function MaintenancePanel({ uid, until }: { uid: string; until: string | null }) {
  const [hours, setHours] = useState("2");
  const set = useAction((h: number | null) => api.setMaintenance(uid, h === null ? null : new Date(Date.now() + h * 3600_000).toISOString()), {
    success: "Maintenance window updated", invalidate: ["fleet"] });
  return (
    <Card title="Maintenance window">
      <p className="text-sm">{until ? `Incident creation suppressed until ${fmtTime(until)}` : "No maintenance window active."}</p>
      <div className="mt-2 flex items-end gap-2">
        <label className="text-xs">Hours<input className={`${input} w-20`} type="number" min="0.5" step="0.5" value={hours} onChange={(e) => setHours(e.target.value)} /></label>
        <Btn busy={set.isPending} onClick={() => set.mutate(Number(hours))} disabled={!(Number(hours) > 0)}>Start window</Btn>
        <Btn kind="ghost" busy={set.isPending} onClick={() => set.mutate(null)} disabled={!until}>End window</Btn>
      </div>
    </Card>
  );
}
