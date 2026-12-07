import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage } from "../api/client";

export interface Resource<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

// Last data per loader (e.g. api.listAgents), so revisited pages show it at once
// and refresh in the background. Inline loaders are new functions each time and
// simply miss the cache.
const cache = new WeakMap<object, unknown>();

/**
 * Load server data, optionally re-polling while the tab is visible.
 * Keeps the previous data on refresh errors so the UI does not flash empty.
 */
export function useResource<T>(load: () => Promise<T>, pollMs?: number): Resource<T> {
  const [data, setData] = useState<T | undefined>(() => cache.get(load) as T | undefined);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(() => !cache.has(load));
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });

  const reload = useCallback(async () => {
    try {
      const loader = loadRef.current;
      const next = await loader();
      cache.set(loader, next);
      setData(next);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
    if (!pollMs) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, pollMs);
    return () => window.clearInterval(timer);
  }, [reload, pollMs]);

  return { data, error, loading, reload };
}
