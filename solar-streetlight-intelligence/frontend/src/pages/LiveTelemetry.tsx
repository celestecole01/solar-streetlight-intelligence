import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { useLive } from "../context/LiveContext";
import { useAction } from "../hooks/useAction";
import { fmt } from "../lib/format";
import { Async, Btn, Card, Empty, input, SourceBadge, Stat } from "../components/ui";

const FAULTS = ["panel_soiling", "partial_shading", "battery_sulfation_aging", "led_open_circuit", "parasitic_drain", "sensor_freeze", "comms_blackout_burst"];

export default function LiveTelemetry() {
  const { source } = useApp();
  const live = useLive();
  const fleet = useQuery({ queryKey: ["fleet", source], queryFn: () => api.fleet(source) });
  const [uid, setUid] = useState("");
  useEffect(() => { if (!uid && fleet.data?.poles.length) setUid(fleet.data.poles[0].uid); }, [fleet.data, uid]);
  const cur = uid ? live.latest[uid] : undefined;
  const fallback = fleet.data?.poles.find((p) => p.uid === uid)?.latest;
  const series = (uid ? live.history[uid] : undefined) ?? [];
  const chart = series.map((r) => ({ t: new Date(r.recorded_at).toLocaleTimeString(), solar_w: r.solar_w, battery_v: r.battery_v, led_w: r.led_w }));
  const v = (a: number | null | undefined, b: number | null | undefined) => (a !== undefined ? a : b);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold">Live Telemetry, Digital Twin and Replay</h1><SourceBadge source={source} />
        <label className="ml-auto text-sm">Pole{" "}
          <select aria-label="Pole" className={`${input} inline w-40`} value={uid} onChange={(e) => setUid(e.target.value)}>
            {(fleet.data?.poles ?? []).map((p) => <option key={p.uid} value={p.uid}>{p.uid}</option>)}
          </select></label>
      </div>
      {!uid ? <Empty>No poles for this data source yet. Start the simulator below, or switch the data source.</Empty> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Solar power" value={fmt(v(cur?.solar_w, fallback?.solar_w), 1, "W")} />
            <Stat label="Battery voltage" value={fmt(v(cur?.battery_v, fallback?.battery_v), 2, "V")} hint="terminal voltage, not state of charge" />
            <Stat label="LED power" value={fmt(v(cur?.led_w, fallback?.led_w), 1, "W")} />
            <Stat label="LED PWM" value={fmt(cur?.led_pwm_pct, 0, "%")} />
            <Stat label="Temperature" value={fmt(cur?.temp_c, 1, "C")} />
          </div>
          <Card title={`Live stream (${live.status}) - last ${chart.length} points`}>
            {chart.length === 0 ? <Empty>Waiting for readings. Start the simulator or send device telemetry.</Empty> : (
              <div className="h-64"><ResponsiveContainer width="100%" height="100%">
                <LineChart data={chart}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="t" minTickGap={40} /><YAxis yAxisId="w" /><YAxis yAxisId="v" orientation="right" domain={["auto", "auto"]} />
                  <Tooltip /><Legend />
                  <Line yAxisId="w" type="monotone" dataKey="solar_w" stroke="#f59e0b" dot={false} isAnimationActive={false} />
                  <Line yAxisId="w" type="monotone" dataKey="led_w" stroke="#38bdf8" dot={false} isAnimationActive={false} />
                  <Line yAxisId="v" type="monotone" dataKey="battery_v" stroke="#10b981" dot={false} isAnimationActive={false} />
                </LineChart></ResponsiveContainer></div>)}
          </Card>
        </>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <SimControls />
        <FaultInjector />
      </div>
      {uid && <TimeTravel uid={uid} />}
    </div>
  );
}

function SimControls() {
  const sim = useQuery({ queryKey: ["sim"], queryFn: api.simStatus, refetchInterval: 5000 });
  const [speed, setSpeed] = useState(60);
  const start = useAction((s: number) => api.simStart(s), { success: "Digital Twin started", invalidate: ["sim", "fleet", "devices"] });
  const stop = useAction(() => api.simStop(), { success: "Digital Twin stopped", invalidate: ["sim"] });
  const change = useAction((s: number) => api.simSpeed(s), { success: (r) => `Speed set to ${r.speed}x`, invalidate: ["sim"] });
  return (
    <Card title="Digital Twin controls" actions={<span className="text-xs">data labelled virtual_twin</span>}>
      <Async q={sim}>{(s) => (
        <div className="space-y-2">
          <p className="text-sm">{s.running ? `Running at ${s.speed}x` : "Stopped"}; ticks {s.ticks}; sim time {s.sim_time ?? "n/a"}</p>
          <div className="flex flex-wrap items-center gap-2">
            <select aria-label="Speed" className={`${input} w-32`} value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
              <option value={1}>1x (real time)</option><option value={60}>60x</option><option value={360}>360x</option></select>
            {!s.running ? <Btn busy={start.isPending} onClick={() => start.mutate(speed)}>Start simulator</Btn>
              : <><Btn kind="danger" busy={stop.isPending} onClick={() => stop.mutate(undefined)}>Stop simulator</Btn>
                <Btn kind="ghost" busy={change.isPending} onClick={() => change.mutate(speed)}>Apply speed</Btn></>}
          </div>
          {s.last_error && <p role="alert" className="text-xs text-red-600">Last tick failed ({s.error_count} total): {s.last_error}</p>}
          <p className="text-xs text-slate-500">{s.note}</p>
        </div>)}
      </Async>
    </Card>
  );
}

function FaultInjector() {
  const sim = useQuery({ queryKey: ["sim"], queryFn: api.simStatus, refetchInterval: 5000 });
  const twin = useQuery({ queryKey: ["fleet", "virtual_twin"], queryFn: () => api.fleet("virtual_twin") });
  const [uid, setUid] = useState("");
  const [type, setType] = useState(FAULTS[0]);
  const [sev, setSev] = useState(0.7);
  const [mins, setMins] = useState("");
  const poles = twin.data?.poles ?? [];
  useEffect(() => { if (!uid && poles.length) setUid(poles[0].uid); }, [poles, uid]);
  const inject = useAction(() => api.injectFault({ uid, fault_type: type, severity: sev, duration_s: mins ? Number(mins) * 60 : null }),
    { success: `Fault injected into the twin`, invalidate: ["sim"] });
  const clear = useAction((f: { uid: string; fault_type: string }) => api.clearFault(f.uid, f.fault_type), { success: (r) => `Cleared ${r.cleared} injection(s)`, invalidate: ["sim"] });
  return (
    <Card title="Fault injector (Digital Twin only)">
      <div className="grid grid-cols-2 gap-2">
        <label className="text-xs">Pole<select className={input} value={uid} onChange={(e) => setUid(e.target.value)}>{poles.map((p) => <option key={p.uid}>{p.uid}</option>)}</select></label>
        <label className="text-xs">Fault<select className={input} value={type} onChange={(e) => setType(e.target.value)}>{FAULTS.map((f) => <option key={f}>{f}</option>)}</select></label>
        <label className="text-xs">Severity {sev.toFixed(1)}<input className="w-full" type="range" min="0" max="1" step="0.1" value={sev} onChange={(e) => setSev(Number(e.target.value))} /></label>
        <label className="text-xs">Duration (min, blank = until cleared)<input className={input} type="number" min="1" value={mins} onChange={(e) => setMins(e.target.value)} /></label>
      </div>
      <div className="mt-2"><Btn busy={inject.isPending} disabled={!uid} onClick={() => inject.mutate(undefined)}>Inject fault</Btn></div>
      {poles.length === 0 && <p className="mt-2 text-xs text-slate-500">Start the simulator first so twin poles exist.</p>}
      <ul className="mt-3 space-y-1 text-sm">
        {(sim.data?.injected_faults ?? []).map((f, i) => (
          <li key={i} className="flex items-center justify-between">{f.uid}: {f.fault_type} (sev {f.severity})
            <Btn kind="ghost" busy={clear.isPending} onClick={() => clear.mutate({ uid: f.uid, fault_type: f.fault_type })}>Clear</Btn></li>))}
      </ul>
      <p className="mt-2 text-xs text-slate-500">Injected faults are simulator ground truth. Diagnostics must detect them from telemetry.</p>
    </Card>
  );
}

function TimeTravel({ uid }: { uid: string }) {
  const { source } = useApp();
  const q = useQuery({ queryKey: ["readings", uid, source], queryFn: () => api.readings(uid, source, 500) });
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(false);
  const rows = q.data?.readings ?? [];
  useEffect(() => { setI(Math.max(0, rows.length - 1)); }, [rows.length, uid]);
  useEffect(() => {
    if (!playing) return;
    const t = window.setInterval(() => setI((x) => { if (x >= rows.length - 1) { setPlaying(false); return x; } return x + 1; }), 150);
    return () => window.clearInterval(t);
  }, [playing, rows.length]);
  const r = rows[i];
  const data = useMemo(() => rows.map((x, k) => ({ k, solar_w: x.solar_w, battery_v: x.battery_v })), [rows]);
  return (
    <Card title="Time-travel replay" actions={<Btn kind="ghost" onClick={() => q.refetch()} busy={q.isFetching}>Reload history</Btn>}>
      <Async q={q} isEmpty={(d) => d.readings.length === 0} emptyText="No stored readings for this pole and data source.">
        {() => (
          <div className="space-y-2">
            <div className="h-40"><ResponsiveContainer width="100%" height="100%"><LineChart data={data}><XAxis dataKey="k" hide /><YAxis yAxisId="a" /><YAxis yAxisId="b" orientation="right" domain={["auto", "auto"]} /><Tooltip />
              <Line yAxisId="a" dataKey="solar_w" stroke="#f59e0b" dot={false} isAnimationActive={false} /><Line yAxisId="b" dataKey="battery_v" stroke="#10b981" dot={false} isAnimationActive={false} /></LineChart></ResponsiveContainer></div>
            <input aria-label="Replay position" className="w-full" type="range" min={0} max={rows.length - 1} value={i} onChange={(e) => { setPlaying(false); setI(Number(e.target.value)); }} />
            <div className="flex items-center gap-2">
              <Btn kind="ghost" onClick={() => { if (i >= rows.length - 1) setI(0); setPlaying((p) => !p); }}>{playing ? "Pause" : "Play"}</Btn>
              {r && <span className="text-sm">{new Date(r.recorded_at).toLocaleString()} | solar {fmt(r.solar_w, 1, "W")} | battery {fmt(r.battery_v, 2, "V")} | LED {fmt(r.led_w, 1, "W")} | quality {r.quality_flag} | {r.data_source}</span>}
            </div>
          </div>)}
      </Async>
    </Card>
  );
}
