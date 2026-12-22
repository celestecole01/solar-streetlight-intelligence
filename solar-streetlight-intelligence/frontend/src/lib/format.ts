export function fmt(v: number | null | undefined, digits = 1, unit = ""): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  return `${v.toFixed(digits)}${unit ? " " + unit : ""}`;
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "n/a" : d.toLocaleString();
}

export function todayLocalISO(): string {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

export interface ErrorMark { lineText: string; column: number; length: number; line: number }

/** Locate a DSL error inside the source so the UI can underline it. Lines and columns are 1-based. */
export function markError(source: string, err: { line: number; column: number; length: number }): ErrorMark | null {
  const lines = source.split("\n");
  const text = lines[err.line - 1];
  if (text === undefined) return null;
  return { lineText: text, column: Math.max(1, err.column), length: Math.max(1, err.length), line: err.line };
}

export function titleCase(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
