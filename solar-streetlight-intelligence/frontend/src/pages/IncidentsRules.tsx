import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { useAction } from "../hooks/useAction";
import { fmtTime, markError } from "../lib/format";
import { Async, Btn, Card, Empty, input, JsonView, SeverityBadge, SourceBadge, th, td } from "../components/ui";
import type { BacktestResult, DslError, Rule, RuleValidation } from "../types/api";

export default function IncidentsRules() {
  return (
    <div className="space-y-4">
      <IncidentPanel />
      <RuleStudio />
    </div>
  );
}

function IncidentPanel() {
  const { source } = useApp();
  const list = useQuery({ queryKey: ["incidents", source], queryFn: () => api.incidents(source) });
  const [id, setId] = useState<number | null>(null);
  useEffect(() => { setId(null); }, [source]);
  const detail = useQuery({ queryKey: ["incident", id], queryFn: () => api.incident(id as number), enabled: id !== null });
  const diag = useAction(() => api.runDiagnostics(source), {
    success: (r) => `Diagnostics finished: ${r.faults_created} new faults, ${r.incidents_created} new incidents, ${r.incidents_updated} updated`, invalidate: ["incidents", "incident", "queue", "fleet"] });
  const ack = useAction((i: number) => api.ackIncident(i), { success: "Incident acknowledged", invalidate: ["incidents", "incident"] });
  const wo = useAction((i: number) => api.createWorkOrder(i), { success: (w) => `Work order #${w.id} created`, invalidate: ["workorders", "incident"] });
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Incidents" className="lg:col-span-1" actions={<><SourceBadge source={source} /><Btn busy={diag.isPending} onClick={() => diag.mutate(undefined)}>Run diagnostics</Btn></>}>
        <Async q={list} isEmpty={(d) => d.length === 0} emptyText="No incidents. Diagnostics need telemetry history; run them after the twin has been running for a while.">
          {(d) => <ul className="space-y-1">{d.map((i) => (
            <li key={i.id}><button onClick={() => setId(i.id)} className={`w-full rounded px-2 py-1 text-left text-sm ${i.id === id ? "bg-amber-500 text-slate-900" : "hover:bg-slate-200 dark:hover:bg-slate-700"}`}>
              <SeverityBadge severity={i.severity} /> {i.uid}: {i.root_cause_type} <span className="text-xs opacity-70">({i.status})</span></button></li>))}</ul>}
        </Async>
      </Card>
      <Card title="Incident detail" className="lg:col-span-2">
        {id === null ? <Empty>Select an incident to see evidence.</Empty> : (
          <Async q={detail}>{(i) => (
            <div className="space-y-3 text-sm">
              <p><strong>Probable cause:</strong> {i.summary} <span className="rounded bg-slate-200 px-1 text-xs dark:bg-slate-700">{i.verification_status}</span></p>
              <p className="text-xs text-slate-500">Opened {fmtTime(i.opened_at)}; confidence {i.evidence?.confidence ?? "n/a"}; {i.correlated_fault_count} correlated symptom(s). A technician must confirm this on site.</p>
              <div><h3 className="font-semibold">Linked symptoms</h3>
                <table className="w-full"><thead><tr><th className={th}>Fault</th><th className={th}>Rule</th><th className={th}>Since</th><th className={th}>State</th></tr></thead>
                  <tbody>{(i.linked_faults ?? []).map((f) => <tr key={f.id} className="border-t border-slate-200 dark:border-slate-700"><td className={td}>{f.fault_type}</td><td className={td} title={f.condition}>{f.rule}</td><td className={td}>{fmtTime(f.detected_at)}</td><td className={td}>{f.cleared ? "cleared" : "active"}</td></tr>)}</tbody></table></div>
              <div><h3 className="font-semibold">Ruled out</h3><p>{(i.evidence?.ruled_out ?? []).join(", ") || "n/a"}</p></div>
              <div><h3 className="font-semibold">Field checklist</h3><ul className="list-disc pl-5">{(i.evidence?.checklist ?? []).map((c: string, k: number) => <li key={k}>{c}</li>)}</ul></div>
              {(i.evidence?.triage ?? []).length > 0 && <div><h3 className="font-semibold">Sensor triage</h3><JsonView data={i.evidence.triage} /></div>}
              <div className="flex gap-2">
                <Btn kind="ghost" disabled={i.status !== "open"} busy={ack.isPending} onClick={() => ack.mutate(i.id)}>Acknowledge</Btn>
                <Btn disabled={i.status === "resolved" || (i.work_order_ids ?? []).length > 0} busy={wo.isPending} onClick={() => wo.mutate(i.id)}>Create work order</Btn>
                {(i.work_order_ids ?? []).length > 0 && <span className="self-center text-xs">Work order(s): {(i.work_order_ids ?? []).join(", ")}</span>}
              </div>
            </div>)}</Async>)}
      </Card>
    </div>
  );
}

function ErrorMarker({ source, errors }: { source: string; errors: DslError[] }) {
  return (
    <div role="alert" className="space-y-2 rounded border border-red-400 bg-red-50 p-2 font-mono text-xs text-red-900 dark:bg-red-950 dark:text-red-200">
      {errors.map((e, i) => {
        const m = markError(source, e);
        return (
          <div key={i}>
            <div>Line {e.line}, column {e.column}: {e.message}</div>
            {m && <pre className="overflow-x-auto">{m.lineText}{"\n"}{" ".repeat(m.column - 1)}{"^".repeat(m.length)}</pre>}
          </div>);
      })}
    </div>
  );
}

function RuleStudio() {
  const { source } = useApp();
  const rules = useQuery({ queryKey: ["rules"], queryFn: api.rules });
  const [sel, setSel] = useState<Rule | null>(null);
  const [name, setName] = useState("");
  const [text, setText] = useState("WHEN battery_v < 11.2 AND led_state FOR 15m THEN FAULT_LOW_BATTERY, HIGH");
  const [val, setVal] = useState<RuleValidation | null>(null);
  const [bt, setBt] = useState<BacktestResult | null>(null);
  const [uid, setUid] = useState("");
  const [hours, setHours] = useState("24");
  const fleet = useQuery({ queryKey: ["fleet", source], queryFn: () => api.fleet(source) });
  useEffect(() => { if (!uid && fleet.data?.poles.length) setUid(fleet.data.poles[0].uid); }, [fleet.data, uid]);
  const pick = (r: Rule) => { setSel(r); setName(r.name); setText(r.source); setVal(null); setBt(null); };
  const history = useQuery({ queryKey: ["rule-history", sel?.id], queryFn: () => api.ruleHistory(sel!.id), enabled: !!sel });

  const validate = useAction(() => api.validateRule(text), { onDone: (v) => { setVal(v); setBt(null); } });
  const test = useAction(() => api.testRule({ source: text, uid, data_source: source, hours: Number(hours) }), { success: (r) => `Dry run: ${r.trigger_count} trigger(s) over ${r.evaluated_samples} samples (nothing was saved)`, onDone: (r) => setBt(r) });
  const create = useAction(() => api.createRule(name, text), { success: "Rule created", invalidate: ["rules"], onDone: (r) => setSel(r) });
  const update = useAction(() => api.updateRule(sel!.id, name, text), { success: (r) => `Saved as version ${r.version}`, invalidate: ["rules", "rule-history"], onDone: (r) => setSel(r) });
  const toggle = useAction((r: Rule) => api.setRuleEnabled(r.id, !r.enabled), { success: (r) => `Rule ${r.enabled ? "enabled" : "disabled"}`, invalidate: ["rules"], onDone: (r) => setSel((c) => (c && c.id === r.id ? r : c)) });

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Rules" className="lg:col-span-1">
        <Async q={rules}>{(rs) => <ul className="space-y-1">{rs.map((r) => (
          <li key={r.id} className="flex items-center gap-1">
            <button className={`flex-1 rounded px-2 py-1 text-left text-sm ${sel?.id === r.id ? "bg-amber-500 text-slate-900" : "hover:bg-slate-200 dark:hover:bg-slate-700"}`} onClick={() => pick(r)}>
              {r.name} <span className="text-xs opacity-70">v{r.version}{r.enabled ? "" : " (off)"}</span></button>
            <Btn kind="ghost" busy={toggle.isPending} onClick={() => toggle.mutate(r)}>{r.enabled ? "Disable" : "Enable"}</Btn></li>))}</ul>}</Async>
        <div className="mt-2"><Btn kind="ghost" onClick={() => { setSel(null); setName(""); setVal(null); setBt(null); }}>New rule</Btn></div>
      </Card>
      <Card title={sel ? `Rule editor - ${sel.name} (v${sel.version})` : "Rule editor - new rule"} className="lg:col-span-2">
        <div className="space-y-2">
          <input aria-label="Rule name" className={input} placeholder="Rule name" value={name} onChange={(e) => setName(e.target.value)} />
          <textarea aria-label="Rule source" spellCheck={false} rows={4} className={`${input} font-mono`} value={text} onChange={(e) => { setText(e.target.value); setVal(null); }} />
          {val && !val.valid && <ErrorMarker source={text} errors={val.errors} />}
          {val && val.valid && <p className="text-sm text-emerald-600">Valid. Fields used: {val.ast_summary.fields_used.join(", ")}; persistence {val.ast_summary.for_sec}s; {val.ast_summary.node_count} AST nodes.</p>}
          <div className="flex flex-wrap items-end gap-2">
            <Btn kind="ghost" busy={validate.isPending} onClick={() => validate.mutate(undefined)}>Validate</Btn>
            <label className="text-xs">Pole<select className={input} value={uid} onChange={(e) => setUid(e.target.value)}>{(fleet.data?.poles ?? []).map((p) => <option key={p.uid}>{p.uid}</option>)}</select></label>
            <label className="text-xs">Hours<input className={`${input} w-20`} type="number" min="1" value={hours} onChange={(e) => setHours(e.target.value)} /></label>
            <Btn kind="ghost" busy={test.isPending} disabled={!uid} onClick={() => test.mutate(undefined)}>Dry-run test</Btn>
            {sel ? <Btn busy={update.isPending} disabled={!name} onClick={() => update.mutate(undefined)}>Save new version</Btn>
              : <Btn busy={create.isPending} disabled={!name} onClick={() => create.mutate(undefined)}>Create rule</Btn>}
          </div>
          {bt && <div className="rounded bg-slate-100 p-2 text-sm dark:bg-slate-900"><p>{bt.explanation}</p>
            <p>Triggered periods: {bt.triggered_periods.length === 0 ? "none" : bt.triggered_periods.map((p) => `${new Date(p.start * 1000).toLocaleString()} - ${p.end ? new Date(p.end * 1000).toLocaleTimeString() : "ongoing"}`).join("; ")}</p>
            <p className="text-xs text-slate-500">False triggers: {bt.false_trigger_count ?? "n/a (no expected events supplied)"}. Dry run: no incidents created.</p></div>}
          {sel && <Async q={history} isEmpty={(h) => h.length === 0} emptyText="No version history.">{(h) => (
            <details><summary className="cursor-pointer text-sm">Version history ({h.length})</summary>
              <ul className="text-xs">{h.map((x, i) => <li key={i}>{fmtTime(x.at)} - {x.action} v{x.version ?? "?"}</li>)}</ul></details>)}</Async>}
        </div>
      </Card>
    </div>
  );
}
