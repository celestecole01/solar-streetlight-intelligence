import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { DataSource } from "../types/api";

interface Toast { id: number; kind: "success" | "error" | "info"; text: string }
interface Ctx {
  source: DataSource;
  setSource: (s: DataSource) => void;
  dark: boolean;
  toggleDark: () => void;
  toasts: Toast[];
  notify: (kind: Toast["kind"], text: string) => void;
  dismiss: (id: number) => void;
}

const AppCtx = createContext<Ctx | null>(null);
let nextId = 1;

function load<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
  } catch { return fallback; }
}

const SOURCES: readonly DataSource[] = ["virtual_twin", "live_esp32", "csv_import", "sample_fixture"];

export function AppProvider({ children }: { children: ReactNode }) {
  const [source, setSourceState] = useState<DataSource>(() => load("ssi_source", SOURCES, "virtual_twin"));
  const [dark, setDark] = useState<boolean>(() => load("ssi_theme", ["dark", "light"] as const, "dark") === "dark");
  const [toasts, setToasts] = useState<Toast[]>([]);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try { localStorage.setItem("ssi_theme", dark ? "dark" : "light"); } catch { /* storage unavailable */ }
  }, [dark]);

  const setSource = useCallback((s: DataSource) => {
    setSourceState(s);
    try { localStorage.setItem("ssi_source", s); } catch { /* storage unavailable */ }
  }, []);
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const notify = useCallback((kind: Toast["kind"], text: string) => {
    const id = nextId++;
    setToasts((t) => [...t.slice(-4), { id, kind, text }]);
    window.setTimeout(() => dismiss(id), kind === "error" ? 9000 : 4000);
  }, [dismiss]);

  const value = useMemo<Ctx>(() => ({ source, setSource, dark, toggleDark: () => setDark((d) => !d), toasts, notify, dismiss }),
    [source, setSource, dark, toasts, notify, dismiss]);
  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export function useApp(): Ctx {
  const c = useContext(AppCtx);
  if (!c) throw new Error("useApp must be used inside AppProvider");
  return c;
}
