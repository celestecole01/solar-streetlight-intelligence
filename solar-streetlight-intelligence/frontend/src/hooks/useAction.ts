import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useApp } from "../context/AppContext";
import { errorMessage } from "../services/api";

/** Mutation with consistent loading, success toast, error toast and cache invalidation. */
export function useAction<V, R>(fn: (v: V) => Promise<R>, opts: {
  success?: string | ((r: R) => string); invalidate?: string[]; onDone?: (r: R, v: V) => void;
} = {}) {
  const qc = useQueryClient();
  const { notify } = useApp();
  return useMutation<R, unknown, V>({
    mutationFn: fn,
    onSuccess: (r, v) => {
      if (opts.success) notify("success", typeof opts.success === "function" ? opts.success(r) : opts.success);
      (opts.invalidate ?? []).forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      opts.onDone?.(r, v);
    },
    onError: (e) => notify("error", errorMessage(e)),
  });
}
