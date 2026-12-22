import { ChangeEvent, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useAction } from "../hooks/useAction";
import { Async, Btn, Card, input, JsonView, th, td } from "../components/ui";

export default function HardwareLab() {
  const fw = useQuery({ queryKey: ["firmware"], queryFn: api.firmware });
  const caps = useQuery({ queryKey: ["caps"], queryFn: api.capabilities });
  const [file, setFile] = useState<File | null>(null);
  const [analysis, setAnalysis] = useState<unknown>(null);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [cmp, setCmp] = useState<unknown>(null);
  const upload = useAction((f: File) => api.uploadFirmware(f), { success: (r) => `Stored and analysed (sha256 ${String(r.sha256).slice(0, 12)}…)`, invalidate: ["firmware"], onDone: (r) => setAnalysis(r) });
  const compare = useAction(() => api.compareFirmware(Number(a), Number(b)), { onDone: (r) => setCmp(r) });
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Hardware and Firmware Lab</h1>
      <Card title="Firmware analysis (static, read-only)">
        <div className="flex flex-wrap items-center gap-2">
          <input aria-label="Firmware file" type="file" onChange={(e: ChangeEvent<HTMLInputElement>) => setFile(e.target.files?.[0] ?? null)} />
          <Btn busy={upload.isPending} disabled={!file} onClick={() => file && upload.mutate(file)}>Upload and analyse</Btn>
        </div>
        <p className="mt-1 text-xs text-slate-500">Files are stored under a generated name and parsed (ELF, ESP32 image, Intel HEX, raw). Nothing is executed or flashed.</p>
        {analysis !== null && <JsonView data={analysis} />}
      </Card>
      <Card title="Stored firmware">
        <Async q={fw} isEmpty={(d) => d.length === 0} emptyText="No firmware uploaded yet.">{(d) => (
          <table className="w-full"><thead><tr><th className={th}>ID</th><th className={th}>File</th><th className={th}>Format</th><th className={th}>Arch</th><th className={th}>Version</th><th className={th}>SHA-256</th></tr></thead>
            <tbody>{d.map((f) => <tr key={f.id} className="border-t border-slate-200 dark:border-slate-700"><td className={td}>{f.id}</td><td className={td}>{f.filename}</td><td className={td}>{f.format}</td><td className={td}>{f.architecture ?? "n/a"}</td><td className={td}>{f.version ?? "n/a"}</td><td className={`${td} font-mono text-xs`}>{f.sha256.slice(0, 16)}…</td></tr>)}</tbody></table>)}</Async>
        <div className="mt-3 flex items-end gap-2">
          <label className="text-xs">A (ID)<input className={`${input} w-20`} value={a} onChange={(e) => setA(e.target.value)} /></label>
          <label className="text-xs">B (ID)<input className={`${input} w-20`} value={b} onChange={(e) => setB(e.target.value)} /></label>
          <Btn busy={compare.isPending} disabled={!a || !b} onClick={() => compare.mutate(undefined)}>Compare binaries</Btn>
        </div>
        {cmp !== null && <JsonView data={cmp} />}
      </Card>
      <Card title="Hardware tooling status">
        <Async q={caps}>{(c) => <ul className="grid grid-cols-2 gap-1 text-sm">{c.capabilities.map((x) => <li key={x.name} className={x.available ? "text-emerald-600" : x.optional ? "text-amber-600" : "text-red-600"}>{x.name}: {x.available ? x.detail : "not available"}</li>)}</ul>}</Async>
        <p className="mt-2 text-xs text-slate-500">Live COM-port and ESP32 inspection is not part of this build; it arrives with the hardware adapter in a later stage.</p>
      </Card>
    </div>
  );
}
