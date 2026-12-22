import { Fragment, FormEvent, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { useAction } from "../hooks/useAction";
import { fmt, fmtTime } from "../lib/format";
import { Async, Btn, Card, Empty, input, JsonView, SeverityBadge, SourceBadge, Stat, th, td } from "../components/ui";
import type { WorkOrder } from "../types/api";

export default function Maintenance() {
  const { source } = useApp();
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2"><h1 className="text-xl font-semibold">Predictive Maintenance, ML Lab and Work Orders</h1><SourceBadge source={source} /></div>
      <KpiCards />
      <QueuePanel />
      <Kanban />
      <MlLab />
    </div>
  );
}

function KpiCards() {
  const { source } = useApp();
  const q = useQuery({ queryKey: ["kpis", source], queryFn: () => api.kpis(source, 30) });
  return (
    <Async q={q}>{(k) => (
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Availability" value={k.availability === null ? "n/a" : `${(k.availability * 100).toFixed(2)}%`} hint={k.reasons.availability} />
        <Stat label="MTTR" value={k.mttr_hours === null ? "n/a" : fmt(k.mttr_hours, 1, "h")} hint={k.reasons.mttr_hours} />
        <Stat label="MTBF" value={k.mtbf_hours === null ? "n/a" : fmt(k.mtbf_hours, 0, "h")} hint={k.reasons.mtbf_hours} />
        <Stat label="False-alert rate" value={k.false_alert_rate === null ? "n/a" : `${(k.false_alert_rate * 100).toFixed(0)}%`} hint={k.reasons.false_alert_rate} />
        <Stat label="Est. Wh recoverable" value={k.estimated_wh_recoverable === null ? "n/a" : k.estimated_wh_recoverable} hint="estimate, not measured" />
      </div>)}</Async>
  );
}

function QueuePanel() {
  const { source } = useApp();
  const q = useQuery({ queryKey: ["queue", source], queryFn: () => api.queue(source) });
  const [open, setOpen] = useState<number | null>(null);
  return (
    <Card title="Maintenance priority queue (transparent 0-100 score)">
      <Async q={q} isEmpty={(d) => d.queue.length === 0} emptyText="No open incidents to prioritise.">{(d) => (
        <table className="w-full"><thead><tr><th className={th}>Score</th><th className={th}>Pole</th><th className={th}>Probable cause</th><th className={th}>Severity</th><th className={th} /></tr></thead>
          <tbody>{d.queue.map((i) => (
            <Fragment key={i.incident_id}>
              <tr className="border-t border-slate-200 dark:border-slate-700"><td className={td}>{i.priority.score}</td><td className={td}>{i.uid}</td><td className={td}>{i.root_cause_type}</td>
                <td className={td}><SeverityBadge severity={i.severity} /></td><td className={td}><button className="underline" onClick={() => setOpen(open === i.incident_id ? null : i.incident_id)}>{open === i.incident_id ? "Hide" : "Why?"}</button></td></tr>
              {open === i.incident_id && <tr><td colSpan={5} className="bg-slate-100 p-2 text-xs dark:bg-slate-900">
                {Object.entries(i.priority.breakdown).map(([k, v]) => `${k}: ${v}`).join(" | ")}<br />{i.priority.notes.join(" ")}</td></tr>}
            </Fragment>))}</tbody></table>)}</Async>
    </Card>
  );
}

const COLS: { key: WorkOrder["status"]; label: string }[] = [
  { key: "open", label: "Open" }, { key: "assigned", label: "Assigned" }, { key: "in_progress", label: "In progress" }, { key: "verified_closed", label: "Verified closed" },
];

function Kanban() {
  const q = useQuery({ queryKey: ["workorders"], queryFn: api.workOrders });
  const [sel, setSel] = useState<number | null>(null);
  const cur = q.data?.find((w) => w.id === sel) ?? null;
  return (
    <Card title="Work orders">
      <Async q={q} isEmpty={(d) => d.length === 0} emptyText="No work orders. Create one from an incident.">{(wos) => (
        <div className="grid gap-3 md:grid-cols-4">
          {COLS.map((c) => (
            <div key={c.key} className="rounded bg-slate-100 p-2 dark:bg-slate-900"><h3 className="mb-1 text-xs font-semibold uppercase">{c.label} ({wos.filter((w) => w.status === c.key).length})</h3>
              <ul className="space-y-1">{wos.filter((w) => w.status === c.key).map((w) => (
                <li key={w.id}><button onClick={() => setSel(w.id)} className={`w-full rounded border p-1 text-left text-xs ${w.id === sel ? "border-amber-500" : "border-slate-300 dark:border-slate-600"}`}>
                  #{w.id} {w.uid}<br />{w.title}{w.assigned_to && <><br />Tech: {w.assigned_to}</>}</button></li>))}</ul></div>))}
        </div>)}</Async>
      {cur && <WorkOrderDetail key={cur.id} wo={cur} />}
      {!cur && q.data && q.data.length > 0 && <p className="mt-2 text-xs text-slate-500">Select a card to assign, update, annotate or close it.</p>}
    </Card>
  );
}

function WorkOrderDetail({ wo }: { wo: WorkOrder }) {
  const [tech, setTech] = useState(wo.assigned_to ?? "");
  const [note, setNote] = useState("");
  const [part, setPart] = useState("");
  const [qty, setQty] = useState("1");
  const [outcome, setOutcome] = useState("true_fault");
  const [notes, setNotes] = useState("");
  const [wh, setWh] = useState("");
  const inv = ["workorders", "incidents", "incident", "queue", "kpis", "fleet"];
  const assign = useAction(() => api.assignWorkOrder(wo.id, tech), { success: "Technician assigned", invalidate: inv });
  const status = useAction((s: string) => api.setWorkOrderStatus(wo.id, s), { success: "Status updated", invalidate: inv });
  const addNote = useAction(() => api.addNote(wo.id, note), { success: "Note added", invalidate: inv, onDone: () => setNote("") });
  const addPart = useAction(() => api.addPart(wo.id, part, Number(qty)), { success: "Part recorded", invalidate: inv, onDone: () => setPart("") });
  const close = useAction(() => api.closeWorkOrder(wo.id, { outcome, notes, estimated_wh_recovered: wh ? Number(wh) : null }), { success: "Work order closed and incident resolved", invalidate: inv });
  const closed = wo.status === "verified_closed";
  const on = (fn: () => void) => (e: FormEvent) => { e.preventDefault(); fn(); };
  return (
    <div className="mt-3 space-y-3 border-t border-slate-300 pt-3 text-sm dark:border-slate-600">
      <h3 className="font-semibold">#{wo.id} {wo.title} - {wo.status}</h3>
      <p className="text-xs text-slate-500">Created {fmtTime(wo.created_at)}; started {fmtTime(wo.started_at)}; closed {fmtTime(wo.closed_at)}</p>
      <div><h4 className="font-semibold">Checklist</h4><ul className="list-disc pl-5">{wo.checklist.map((c, i) => <li key={i}>{c}</li>)}</ul></div>
      {!closed && (
        <>
          <form className="flex items-end gap-2" onSubmit={on(() => assign.mutate(undefined))}>
            <label className="text-xs">Technician<input className={input} value={tech} onChange={(e) => setTech(e.target.value)} /></label>
            <Btn type="submit" busy={assign.isPending} disabled={tech.trim().length < 2}>{wo.assigned_to ? "Reassign" : "Assign"}</Btn>
            {wo.status === "assigned" && <Btn kind="ghost" busy={status.isPending} onClick={() => status.mutate("in_progress")}>Start work</Btn>}
          </form>
          <form className="flex items-end gap-2" onSubmit={on(() => addNote.mutate(undefined))}>
            <label className="flex-1 text-xs">Inspection note<input className={input} value={note} onChange={(e) => setNote(e.target.value)} /></label>
            <Btn type="submit" busy={addNote.isPending} disabled={!note.trim()}>Add note</Btn>
          </form>
          <form className="flex items-end gap-2" onSubmit={on(() => addPart.mutate(undefined))}>
            <label className="flex-1 text-xs">Part used<input className={input} value={part} onChange={(e) => setPart(e.target.value)} /></label>
            <label className="text-xs">Qty<input className={`${input} w-16`} type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value)} /></label>
            <Btn type="submit" busy={addPart.isPending} disabled={!part.trim()}>Add part</Btn>
          </form>
          <form className="space-y-2 rounded border border-slate-300 p-2 dark:border-slate-600" onSubmit={on(() => close.mutate(undefined))}>
            <h4 className="font-semibold">Close work order (requires technician outcome)</h4>
            <div className="flex flex-wrap items-end gap-2">
              <label className="text-xs">Outcome<select className={input} value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="true_fault">True fault</option><option value="false_positive">False positive</option><option value="sensor_issue">Sensor issue</option></select></label>
              <label className="text-xs">Estimated Wh recovered (estimate)<input className={input} type="number" min="0" value={wh} onChange={(e) => setWh(e.target.value)} /></label>
            </div>
            <label className="block text-xs">Resolution notes<textarea className={input} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
            <Btn type="submit" busy={close.isPending} disabled={wo.status !== "in_progress" || !notes.trim()} title={wo.status !== "in_progress" ? "Start work first" : ""}>Close and confirm outcome</Btn>
            {wo.status !== "in_progress" && <p className="text-xs text-slate-500">Assign a technician and start work before closing.</p>}
          </form>
        </>
      )}
      {wo.notes.length > 0 && <div><h4 className="font-semibold">Notes</h4><ul className="text-xs">{wo.notes.map((n, i) => <li key={i}>{fmtTime(n.at)} {n.by}: {n.text}</li>)}</ul></div>}
      {wo.parts_used.length > 0 && <div><h4 className="font-semibold">Parts</h4><ul className="text-xs">{wo.parts_used.map((p, i) => <li key={i}>{p.quantity} x {p.name}</li>)}</ul></div>}
      {closed && <p>Outcome: {wo.technician_outcome}. {wo.resolution_notes}{wo.estimated_wh_recovered !== null && ` (estimated ${wo.estimated_wh_recovered} Wh recovered)`}</p>}
    </div>
  );
}

function MlLab() {
  const { source } = useApp();
  const models = useQuery({ queryKey: ["models"], queryFn: api.models });
  const fleet = useQuery({ queryKey: ["fleet", source], queryFn: () => api.fleet(source) });
  const [uid, setUid] = useState("");
  useEffect(() => { if (!uid && fleet.data?.poles.length) setUid(fleet.data.poles[0].uid); }, [fleet.data, uid]);
  const deg = useQuery({ queryKey: ["degradation", uid, source], queryFn: () => api.degradation(uid, source, 90), enabled: !!uid });
  const [result, setResult] = useState<unknown>(null);
  const selftest = useAction(() => api.mlSelftest(), { success: "Synthetic self-test finished", invalidate: ["models"], onDone: (r) => setResult(r) });
  const train = useAction(() => api.mlTrain(source), { success: "Model trained (experimental)", invalidate: ["models"], onDone: (r) => setResult(r) });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="ML lab (experimental)" actions={<><Btn kind="ghost" busy={selftest.isPending} onClick={() => selftest.mutate(undefined)}>Synthetic self-test</Btn><Btn busy={train.isPending} onClick={() => train.mutate(undefined)}>Train on stored data</Btn></>}>
        <p className="mb-2 text-xs text-amber-700 dark:text-amber-300">Models are experimental. The self-test uses generated data and its scores are NOT field accuracy. Training needs at least 60 complete daily records.</p>
        <Async q={models} isEmpty={(d) => d.length === 0} emptyText="No models yet.">{(ms) => (
          <ul className="space-y-1 text-sm">{ms.slice(0, 6).map((m) => <li key={m.id}>#{m.id} {m.algorithm} - {m.samples} samples, origin {m.dataset_origin}, {m.experimental ? "experimental" : ""} ({fmtTime(m.trained_at)})</li>)}</ul>)}</Async>
        {result !== null && <JsonView data={result} />}
      </Card>
      <Card title="Degradation trends (Theil-Sen)" actions={<select aria-label="Trend pole" className={`${input} w-32`} value={uid} onChange={(e) => setUid(e.target.value)}>{(fleet.data?.poles ?? []).map((p) => <option key={p.uid}>{p.uid}</option>)}</select>}>
        {!uid ? <Empty>No poles.</Empty> : (
          <Async q={deg}>{(d) => (
            <div className="space-y-2 text-sm">
              {d.note && <p>{d.note}</p>}
              {Object.entries(d.trends).map(([k, t]) => (
                <div key={k} className="rounded bg-slate-100 p-2 dark:bg-slate-900"><strong>{k}</strong>: {t.status}
                  {t.slope_per_day !== null && <> - slope {t.slope_per_day.toExponential(2)} per day ({t.n_observations} days)</>}
                  {t.days_to_threshold !== null && <> - est. {t.days_to_threshold} days to threshold</>}
                  <ul className="list-disc pl-5 text-xs text-slate-600 dark:text-slate-300">{t.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></div>))}
            </div>)}</Async>)}
      </Card>
    </div>
  );
}
