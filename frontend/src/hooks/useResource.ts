/** Polling data hook with abort handling and visibility awareness. */

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";

export interface ResourceState<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  lastUpdated: number | null;
}

export interface ResourceOptions {
  intervalMs?: number;
  enabled?: boolean;
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof DOMException && error.name === "AbortError") {
    return new ApiError(0, "Request aborted");
  }
  return new ApiError(0, error instanceof Error ? error.message : "Unknown error");
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

/**
 * Fetch a resource once and then on an interval. The fetcher is kept in a ref so
 * callers do not need to memoize it; effects re-run on `key`, `enabled` changes
 * and manual refreshes. Polling skips hidden tabs and keeps the last good data
 * when a refresh fails (the error is surfaced alongside it).
 */
export function useResource<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  key: string,
  options: ResourceOptions = {},
): ResourceState<T> & { refresh: () => void } {
  const { intervalMs = 0, enabled = true } = options;
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const [state, setState] = useState<ResourceState<T>>({
    data: null,
    error: null,
    loading: enabled,
    lastUpdated: null,
  });
  const [nonce, setNonce] = useState(0);
  const refresh = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const controller = new AbortController();
    let timer: number | undefined;

    const tick = async () => {
      if (document.hidden) {
        timer = window.setTimeout(tick, intervalMs || 1000);
        return;
      }
      try {
        const data = await fetcherRef.current(controller.signal);
        if (!cancelled) {
          setState({ data, error: null, loading: false, lastUpdated: Date.now() });
        }
      } catch (error) {
        if (!cancelled && !isAbort(error)) {
          setState((previous) => ({
            ...previous,
            error: toApiError(error),
            loading: false,
          }));
        }
      } finally {
        if (!cancelled && intervalMs > 0) {
          timer = window.setTimeout(tick, intervalMs);
        }
      }
    };

    void tick();
    return () => {
      cancelled = true;
      controller.abort();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [key, enabled, intervalMs, nonce]);

  return { ...state, refresh };
}
