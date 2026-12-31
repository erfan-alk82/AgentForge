import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { RunEvent } from "../api/types";
import { openEventSource } from "./eventSource";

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

  // Keep the timeline mounted while the same task reconnects after Continue.
  // Replay is deduplicated by sequence below.
  useEffect(() => setEvents([]), [runId]);

  useEffect(() => {
    setState("connecting");
    // A resumed run goes on after an earlier `run.failed`, so only the latest event counts.
    let lastType = "";

    // A stream opened again replays the history; events already shown are skipped by `seq`.
    const close = openEventSource(api.runEventsUrl(runId), (source) => {
      source.addEventListener("open", () => setState("live"));
      source.addEventListener("run", (message) => {
        const event = JSON.parse((message as MessageEvent<string>).data) as RunEvent;
        lastType = event.type;
        setEvents((current) =>
          current.some((e) => e.seq === event.seq) ? current : [...current, event],
        );
      });
      // The server closes the stream when the run is over; otherwise it is reconnected.
      source.addEventListener("error", () => {
        if (TERMINAL.has(lastType)) {
          setState("ended");
          close();
          return;
        }
        setState((current) => (current === "ended" ? current : "reconnecting"));
      });
    });

    return () => close();
  }, [runId, generation]);

  return { events, state };
}
