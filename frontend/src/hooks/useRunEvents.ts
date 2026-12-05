import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { RunEvent } from "../api/types";

export type StreamState = "connecting" | "live" | "ended" | "reconnecting";

const TERMINAL = new Set(["run.completed", "run.failed", "run.cancelled"]);

/** Subscribe to a run's SSE stream; the server replays history first. */
export function useRunEvents(runId: string): { events: RunEvent[]; state: StreamState } {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [state, setState] = useState<StreamState>("connecting");

  useEffect(() => {
    setEvents([]);
    setState("connecting");
    const source = new EventSource(api.runEventsUrl(runId));

    source.addEventListener("open", () => setState("live"));
    source.addEventListener("run", (message) => {
      const event = JSON.parse((message as MessageEvent<string>).data) as RunEvent;
      setEvents((current) =>
        current.some((e) => e.seq === event.seq) ? current : [...current, event],
      );
      if (TERMINAL.has(event.type)) {
        setState("ended");
        source.close();
      }
    });
    // EventSource reconnects on its own and resumes via Last-Event-ID.
    source.addEventListener("error", () => {
      setState((current) => (current === "ended" ? current : "reconnecting"));
    });

    return () => source.close();
  }, [runId]);

  return { events, state };
}
