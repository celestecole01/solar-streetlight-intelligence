import { useEffect, useRef, useState } from "react";
import type { DataSource } from "../types/api";

export interface LiveReading {
  uid: string; data_source: DataSource; recorded_at: string; sequence_no: number;
  solar_w: number | null; battery_v: number | null; led_w: number | null; led_pwm_pct: number | null;
  led_state: boolean | null; temp_c: number | null; quality_flag: string;
}
export type SseStatus = "connecting" | "connected" | "reconnecting" | "unsupported";
const HISTORY = 240;

/** One EventSource per data source. EventSource reconnects by itself; we surface that state in the UI. */
export function useSSE(source: DataSource) {
  const [status, setStatus] = useState<SseStatus>("connecting");
  const [latest, setLatest] = useState<Record<string, LiveReading>>({});
  const [history, setHistory] = useState<Record<string, LiveReading[]>>({});
  const [count, setCount] = useState(0);
  const buf = useRef<LiveReading[]>([]);

  useEffect(() => {
    if (typeof EventSource === "undefined") { setStatus("unsupported"); return; }
    setStatus("connecting"); setLatest({}); setHistory({}); buf.current = [];
    const es = new EventSource(`/api/v1/stream?data_source=${source}`);
    es.onopen = () => setStatus("connected");
    es.onerror = () => setStatus("reconnecting");
    es.addEventListener("reading", (ev) => {
      try { buf.current.push(JSON.parse((ev as MessageEvent).data) as LiveReading); } catch { /* ignore malformed event */ }
    });
    // Batch state updates (simulator at 360x emits many events per second).
    const timer = window.setInterval(() => {
      if (!buf.current.length) return;
      const batch = buf.current; buf.current = [];
      setLatest((prev) => { const n = { ...prev }; batch.forEach((r) => { n[r.uid] = r; }); return n; });
      setHistory((prev) => {
        const n = { ...prev };
        batch.forEach((r) => { n[r.uid] = [...(n[r.uid] ?? []), r].slice(-HISTORY); });
        return n;
      });
      setCount((c) => c + batch.length);
    }, 500);
    return () => { es.close(); window.clearInterval(timer); };
  }, [source]);

  return { status, latest, history, count };
}
