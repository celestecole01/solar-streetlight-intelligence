import { createContext, useContext } from "react";
import type { useSSE } from "../hooks/useSSE";

export type LiveState = ReturnType<typeof useSSE>;
export const LiveCtx = createContext<LiveState | null>(null);

export function useLive(): LiveState {
  const c = useContext(LiveCtx);
  if (!c) throw new Error("useLive must be used inside LiveCtx.Provider");
  return c;
}
