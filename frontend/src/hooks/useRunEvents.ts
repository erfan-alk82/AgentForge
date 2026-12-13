import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { RunEvent } from "../api/types";

export type StreamState = "connecting" | "live" | "ended" | "reconnecting";

const TERMINAL = new Set(["run.completed", "run.failed", "run.cancelled"]);

/**
 * Subscribe to a run's SSE stream; the server replays history first, then ends the stream
 * once the run is over. Bump `generation` to subscribe again (after resuming a run).
 */
export function useRunEvents(
  runId: string,
  generation = 0,
): { events: RunEvent[]; state: StreamState } {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [state, setState] = useState<StreamState>("connecting");

  useEffect(() => {
    setEvents([]);
    setState("connecting");
    const source = new EventSource(api.runEventsUrl(runId));
    // A resumed run goes on after an earlier `run.failed`, so only the latest event counts.
    let lastType = "";

    source.addEventListener("open", () => setState("live"));
    source.addEventListener("run", (message) => {
      const event = JSON.parse((message as MessageEvent<string>).data) as RunEvent;
      lastType = event.type;
      setEvents((current) =>
        current.some((e) => e.seq === event.seq) ? current : [...current, event],
      );
    });
    // The server closes the stream when the run is over; otherwise EventSource reconnects
    // on its own and resumes via Last-Event-ID.
    source.addEventListener("error", () => {
      if (TERMINAL.has(lastType)) {
        setState("ended");
        source.close();
        return;
      }
      setState((current) => (current === "ended" ? current : "reconnecting"));
    });

    return () => source.close();
  }, [runId, generation]);

  return { events, state };
}
