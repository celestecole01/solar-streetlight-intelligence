import { Component, ErrorInfo, ReactNode } from "react";
import { UseQueryResult } from "@tanstack/react-query";
import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { errorMessage } from "../services/api";
import type { DataSource } from "../types/api";

export const card = "rounded-lg border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-800";
export const input = "w-full rounded border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-900";
export const th = "px-2 py-1 text-left text-xs font-semibold uppercase text-slate-500 dark:text-slate-400";
export const td = "px-2 py-1 text-sm";

export function Card({ title, actions, children, className = "" }: { title?: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`${card} ${className}`}>
      {(title || actions) && (
        <header className="mb-2 flex items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold">{title}</h2>}
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      {children}
    </section>
  );
}

export function Btn({ children, onClick, disabled, busy, kind = "primary", type = "button", title }: {
  children: ReactNode; onClick?: () => void; disabled?: boolean; busy?: boolean; kind?: "primary" | "ghost" | "danger"; type?: "button" | "submit"; title?: string;
}) {
  const colors = kind === "primary" ? "bg-amber-500 text-slate-900 hover:bg-amber-400"
    : kind === "danger" ? "bg-red-600 text-white hover:bg-red-500"
    : "border border-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700";
  return (
    <button type={type} title={title} onClick={onClick} disabled={disabled || busy}
      className={`inline-flex items-center gap-1 rounded px-3 py-1 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 ${colors}`}>
      {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}{children}
    </button>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div role="status" className="flex items-center gap-2 p-3 text-sm text-slate-500"><Loader2 className="animate-spin" size={16} />{label}…</div>;
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-2 rounded border border-red-400 bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950 dark:text-red-200">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      <div className="flex-1">{errorMessage(error)}</div>
      {onRetry && <button className="inline-flex items-center gap-1 underline" onClick={onRetry}><RefreshCw size={12} />Retry</button>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="p-3 text-sm text-slate-500">{children}</p>;
}

export function Async<T>({ q, children, isEmpty, emptyText = "Nothing to show yet." }: {
  q: UseQueryResult<T>; children: (data: T) => ReactNode; isEmpty?: (d: T) => boolean; emptyText?: string;
}) {
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (q.data === undefined) return <Empty>{emptyText}</Empty>;
  if (isEmpty && isEmpty(q.data)) return <Empty>{emptyText}</Empty>;
  return <>{children(q.data)}</>;
}

const SOURCE_STYLE: Record<DataSource, string> = {
  live_esp32: "bg-emerald-600 text-white", virtual_twin: "bg-violet-600 text-white",
  csv_import: "bg-sky-600 text-white", sample_fixture: "bg-slate-600 text-white",
};
const SOURCE_LABEL: Record<DataSource, string> = {
  live_esp32: "LIVE ESP32", virtual_twin: "VIRTUAL TWIN (simulated)", csv_import: "CSV IMPORT", sample_fixture: "SAMPLE FIXTURE (synthetic)",
};
export function SourceBadge({ source }: { source: DataSource }) {
  return <span title="Data provenance" className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${SOURCE_STYLE[source]}`}>{SOURCE_LABEL[source]}</span>;
}

const SEV: Record<string, string> = {
  LOW: "bg-slate-500 text-white", MEDIUM: "bg-amber-500 text-slate-900", HIGH: "bg-orange-600 text-white", CRITICAL: "bg-red-700 text-white",
};
export function SeverityBadge({ severity }: { severity: string }) {
  return <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${SEV[severity] ?? "bg-slate-500 text-white"}`}>{severity}</span>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className={card}>
      <div className="text-xs uppercase text-slate-500 dark:text-slate-400">{label}</div>
      <div className="text-2xl font-semibold">{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function JsonView({ data }: { data: unknown }) {
  return <pre className="max-h-64 overflow-auto rounded bg-slate-100 p-2 text-xs dark:bg-slate-900">{JSON.stringify(data, null, 2)}</pre>;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error("UI error", error, info.componentStack); }
  render() {
    if (this.state.error) {
      return (
        <div className="p-6">
          <ErrorBox error={this.state.error} />
          <button className="mt-3 underline" onClick={() => this.setState({ error: null })}>Try again</button>
        </div>
      );
    }
    return this.props.children;
  }
}
