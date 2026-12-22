import { useEffect, useRef } from "react";

type Listener = (kind: string) => void;

const listeners = new Set<Listener>();
let source: EventSource | null = null;

/** One stream for the whole app: browsers allow only a few connections per server. */
function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  if (!source && typeof EventSource !== "undefined") {
    source = new EventSource("/api/v1/events");
    source.addEventListener("project", (message) => {
      const { kind } = JSON.parse((message as MessageEvent<string>).data) as { kind: string };
      listeners.forEach((each) => each(kind));
    });
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      source?.close();
      source = null;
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
        if (latest.current.prefixes.some((prefix) => kind.startsWith(prefix))) {
          void latest.current.reload();
        }
      }),
    [],
  );
}
