import { useQuery } from "@tanstack/react-query";
import { api, download } from "../services/api";
import { useApp } from "../context/AppContext";
import { useAction } from "../hooks/useAction";
import { fmtTime } from "../lib/format";
import { Async, Btn, Card, JsonView, SourceBadge } from "../components/ui";
import { useState } from "react";

export default function ReportsOps() {
  const { source, notify } = useApp();
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  const backups = useQuery({ queryKey: ["backups"], queryFn: api.backups });
  const audit = useQuery({ queryKey: ["audit"], queryFn: api.auditVerify });
  const [last, setLast] = useState<unknown>(null);
  const [token, setToken] = useState(() => localStorage.getItem("ssi_admin_token") ?? "");
  const pdf = useAction(() => download("/reports/fleet.pdf", { data_source: source }, `ssi-fleet-${source}.pdf`), { success: "PDF report downloaded" });
  const csv = useAction(() => download("/reports/fleet.csv", { data_source: source }, `ssi-fleet-${source}.csv`), { success: "CSV report downloaded" });
  const backup = useAction(() => api.backup(), { success: (b) => (b.verified ? "Backup created and verified" : "Backup created but NOT verified"), invalidate: ["backups", "audit"], onDone: (b) => setLast(b) });
  const verify = useAction((n: string) => api.verifyBackup(n), { success: (b) => (b.verified ? "Backup verified" : "Backup failed verification"), onDone: (b) => setLast(b) });
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Reports, Security and System Operations</h1>
      <Card title="Reports" actions={<SourceBadge source={source} />}>
        <div className="flex gap-2"><Btn busy={pdf.isPending} onClick={() => pdf.mutate(undefined)}>Download PDF</Btn><Btn kind="ghost" busy={csv.isPending} onClick={() => csv.mutate(undefined)}>Download CSV</Btn></div>
        <p className="mt-1 text-xs text-slate-500">Reports use the stored daily energy buckets for the selected data source only, and carry the source banner.</p>
      </Card>
      <Card title="Database backup (SQLite online backup, verified)">
        <Btn busy={backup.isPending} onClick={() => backup.mutate(undefined)}>Create and verify backup</Btn>
        <Async q={backups} isEmpty={(d) => d.length === 0} emptyText="No backups yet.">{(d) => (
          <ul className="mt-2 space-y-1 text-sm">{d.map((b) => <li key={b.name} className="flex items-center gap-2">{b.name} ({(b.size_bytes / 1024).toFixed(0)} KB)
            <Btn kind="ghost" busy={verify.isPending} onClick={() => verify.mutate(b.name)}>Verify</Btn></li>)}</ul>)}</Async>
        {last !== null && <JsonView data={last} />}
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="System status"><Async q={status}>{(s) => (
          <ul className="text-sm"><li>Version {s.version}</li><li>Database integrity: {s.database_ok ? "ok" : "FAILED"}</li><li>WAL: {s.wal_mode ? "on" : "off"}; foreign keys: {s.foreign_keys ? "on" : "off"}</li><li>Tables: {s.table_count}</li><li>Bound to {s.host}:{s.port}</li></ul>)}</Async></Card>
        <Card title="Security"><Async q={audit}>{(a) => <p className="text-sm">Audit log hash chain: {a.valid ? "intact" : `BROKEN at entry ${a.broken_at_id}`}</p>}</Async>
          <label className="mt-2 block text-xs">Admin token (sent as X-Admin-Token when the server sets SSI_ADMIN_TOKEN)
            <input type="password" className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-900" value={token} onChange={(e) => setToken(e.target.value)} /></label>
          <div className="mt-1"><Btn kind="ghost" onClick={() => { localStorage.setItem("ssi_admin_token", token); notify("success", token ? "Admin token saved in this browser" : "Admin token cleared"); }}>Save token</Btn></div>
          <p className="mt-1 text-xs text-slate-500">Last refreshed {fmtTime(new Date().toISOString())}</p></Card>
      </div>
    </div>
  );
}
