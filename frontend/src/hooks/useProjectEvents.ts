import { useEffect, useRef } from "react";
import { openEventSource } from "./eventSource";

/** `null` means "anything may have changed": the stream was away for a while. */
type Listener = (kind: string | null) => void;

const listeners = new Set<Listener>();
let close: (() => void) | null = null;

/** One stream for the whole app: browsers allow only a few connections per server. */
function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  if (!close && typeof EventSource !== "undefined") {
    let wasLost = false;
    close = openEventSource("/api/v1/events", (source) => {
      source.addEventListener("project", (message) => {
        const { kind } = JSON.parse((message as MessageEvent<string>).data) as { kind: string };
        listeners.forEach((each) => each(kind));
      });
      source.addEventListener("error", () => {
        wasLost = true;
      });
      source.addEventListener("open", () => {
        if (!wasLost) return;
        wasLost = false;
        listeners.forEach((each) => each(null));
      });
    });
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      close?.();
      close = null;
    }
  };
}

/** Reload when something with one of these prefixes changes, whoever changed it. */
export function useProjectEvents(prefixes: readonly string[], reload: () => unknown) {
  const latest = useRef({ prefixes, reload });
  useEffect(() => {
    latest.current = { prefixes, reload };
  });
  useEffect(
    () =>
      subscribe((kind) => {
        if (kind === null || latest.current.prefixes.some((prefix) => kind.startsWith(prefix))) {
          void latest.current.reload();
        }
      }),
    [],
  );
}
