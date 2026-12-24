import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage, NETWORK_ERROR_MESSAGE } from "../api/client";

export interface Resource<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

/** How often a load that isn't polled is tried again while the backend is unreachable. */
export const RECONNECT_MS = 5_000;

// Last data per loader (e.g. api.listAgents), so revisited pages show it at once
// and refresh in the background. Inline loaders are new functions each time and
// simply miss the cache.
const cache = new WeakMap<object, unknown>();

/**
 * Load server data, optionally re-polling while the tab is visible.
 * Keeps the previous data on refresh errors so the UI does not flash empty, never lets
 * an older answer replace a newer one, and recovers by itself after a lost connection.
 */
export function useResource<T>(load: () => Promise<T>, pollMs?: number): Resource<T> {
  const [data, setData] = useState<T | undefined>(() => cache.get(load) as T | undefined);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(() => !cache.has(load));
  const loadRef = useRef(load);
  const requests = useRef({ started: 0, applied: 0, running: 0 });
  useEffect(() => {
    loadRef.current = load;
  });

  const reload = useCallback(async () => {
    const seq = ++requests.current.started;
    requests.current.running += 1;
    // False once a request that started later has already answered.
    const isLatest = () => {
      if (seq < requests.current.applied) return false;
      requests.current.applied = seq;
      return true;
    };
    try {
      const loader = loadRef.current;
      const next = await loader();
      if (!isLatest()) return;
      cache.set(loader, next);
      setData(next);
      setError(null);
    } catch (err) {
      if (isLatest()) setError(errorMessage(err));
    } finally {
      requests.current.running -= 1;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
    if (!pollMs) return;
    const timer = window.setInterval(() => {
      // A slow server is not asked again until it has answered.
      if (document.visibilityState === "visible" && requests.current.running === 0) void reload();
    }, pollMs);
    return () => window.clearInterval(timer);
  }, [reload, pollMs]);

  const isOffline = error === NETWORK_ERROR_MESSAGE;
  useEffect(() => {
    if (!isOffline || pollMs) return;
    const timer = window.setInterval(() => {
      if (requests.current.running === 0) void reload();
    }, RECONNECT_MS);
    return () => window.clearInterval(timer);
  }, [isOffline, pollMs, reload]);

  return { data, error, loading, reload };
}
