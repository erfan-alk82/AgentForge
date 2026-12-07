import { useCallback, useEffect, useState, type SetStateAction } from "react";

/**
 * Values that should survive leaving a page: kept in memory for the session and
 * mirrored to sessionStorage (per tab) so a reload keeps them too. Storage can
 * be unavailable or full; the in-memory copy still works then.
 */
const memory = new Map<string, unknown>();
const PREFIX = "agentforge.keep.";

export function readKept<T>(key: string, fallback: T): T {
  if (memory.has(key)) return memory.get(key) as T;
  try {
    const raw = sessionStorage.getItem(PREFIX + key);
    if (raw !== null) {
      const value = JSON.parse(raw) as T;
      memory.set(key, value);
      return value;
    }
  } catch {
    // Unavailable or corrupt storage: use the fallback.
  }
  return fallback;
}

export function writeKept<T>(key: string, value: T, options: { memoryOnly?: boolean } = {}): void {
  memory.set(key, value);
  if (options.memoryOnly) return;
  try {
    sessionStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // Quota or private mode: the in-memory copy is enough for this session.
  }
}

export function forget(key: string): void {
  memory.delete(key);
  try {
    sessionStorage.removeItem(PREFIX + key);
  } catch {
    // Nothing to do.
  }
}

/** useState that remembers its value under `key` across page changes. */
export function useKeptState<T>(
  key: string,
  initial: T | (() => T),
  options: { memoryOnly?: boolean } = {},
): [T, (next: SetStateAction<T>) => void] {
  const [value, setValue] = useState<T>(() =>
    readKept(key, typeof initial === "function" ? (initial as () => T)() : initial),
  );
  const memoryOnly = options.memoryOnly ?? false;

  useEffect(() => {
    writeKept(key, value, { memoryOnly });
  }, [key, value, memoryOnly]);

  const set = useCallback((next: SetStateAction<T>) => setValue(next), []);
  return [value, set];
}
