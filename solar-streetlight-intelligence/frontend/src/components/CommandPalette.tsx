import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useApp } from "../context/AppContext";
import { NAV } from "./nav";
import { DATA_SOURCES } from "../types/api";

interface Cmd { id: string; label: string; run: () => void }

export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const nav = useNavigate();
  const { setSource, toggleDark } = useApp();
  const ref = useRef<HTMLInputElement>(null);
  const devices = useQuery({ queryKey: ["devices"], queryFn: api.devices, enabled: open });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen((o) => !o); }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { if (open) { setQ(""); setIdx(0); setTimeout(() => ref.current?.focus(), 0); } }, [open]);

  const cmds = useMemo<Cmd[]>(() => [
    ...NAV.map((n) => ({ id: `nav-${n.to}`, label: `Go to ${n.label}`, run: () => nav(n.to) })),
    ...DATA_SOURCES.map((s) => ({ id: `src-${s.value}`, label: `Filter data: ${s.label}`, run: () => setSource(s.value) })),
    { id: "theme", label: "Toggle dark/light theme", run: toggleDark },
    ...(devices.data ?? []).map((d) => ({ id: `dev-${d.uid}`, label: `Open pole ${d.uid} (${d.zone_name})`, run: () => nav(`/poles?uid=${encodeURIComponent(d.uid)}`) })),
  ], [devices.data, nav, setSource, toggleDark]);
  const shown = cmds.filter((c) => c.label.toLowerCase().includes(q.toLowerCase())).slice(0, 12);

  if (!open) return null;
  const choose = (c: Cmd | undefined) => { if (c) { c.run(); setOpen(false); } };
  return (
    <div role="dialog" aria-label="Command palette" className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-24" onClick={() => setOpen(false)}>
      <div className="w-full max-w-lg rounded-lg bg-white p-3 shadow-xl dark:bg-slate-800" onClick={(e) => e.stopPropagation()}>
        <input ref={ref} value={q} onChange={(e) => { setQ(e.target.value); setIdx(0); }} placeholder="Type a command or pole id…"
          className="mb-2 w-full rounded border border-slate-300 bg-transparent px-2 py-1 dark:border-slate-600"
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, shown.length - 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
            if (e.key === "Enter") choose(shown[idx]);
          }} />
        <ul>
          {shown.length === 0 && <li className="p-2 text-sm text-slate-500">No matches</li>}
          {shown.map((c, i) => (
            <li key={c.id}>
              <button className={`w-full rounded px-2 py-1 text-left text-sm ${i === idx ? "bg-amber-500 text-slate-900" : ""}`} onClick={() => choose(c)}>{c.label}</button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
