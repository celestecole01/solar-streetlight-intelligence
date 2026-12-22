import { renderHook, act } from "@testing-library/react";
import { useSSE } from "./useSSE";

class FakeES {
  static last: FakeES;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  listeners: Record<string, (e: MessageEvent) => void> = {};
  closed = false;
  constructor(public url: string) { FakeES.last = this; }
  addEventListener(n: string, f: (e: MessageEvent) => void) { this.listeners[n] = f; }
  close() { this.closed = true; }
}

test("tracks connection state, batches readings and closes on unmount", () => {
  vi.useFakeTimers();
  (globalThis as unknown as { EventSource: unknown }).EventSource = FakeES;
  const { result, unmount } = renderHook(() => useSSE("virtual_twin"));
  expect(FakeES.last.url).toContain("data_source=virtual_twin");
  act(() => FakeES.last.onopen?.());
  expect(result.current.status).toBe("connected");
  act(() => FakeES.last.onerror?.());
  expect(result.current.status).toBe("reconnecting");
  act(() => {
    FakeES.last.listeners["reading"]({ data: JSON.stringify({ uid: "T1", solar_w: 5, recorded_at: "2026-01-01T00:00:00Z" }) } as MessageEvent);
    vi.advanceTimersByTime(600);
  });
  expect(result.current.latest["T1"].solar_w).toBe(5);
  expect(result.current.count).toBe(1);
  const es = FakeES.last;
  unmount();
  expect(es.closed).toBe(true);
  vi.useRealTimers();
});
