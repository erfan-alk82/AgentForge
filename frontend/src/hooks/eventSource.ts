/** The first wait before opening a stream the browser gave up on; it doubles each time. */
export const REOPEN_MS = 3_000;
/** A server that will never accept the stream (no such task, signed out) is asked this often. */
export const REOPEN_MAX_MS = 30_000;

/**
 * An EventSource reconnects on its own after a dropped connection, but gives up for good
 * when the server answers with an error (a restart behind a proxy does that). This one
 * then starts over. `attach` adds the listeners to each new source; returns a close.
 */
export function openEventSource(url: string, attach: (source: EventSource) => void): () => void {
  let source: EventSource;
  let timer: number | undefined;
  let isDone = false;
  let wait = REOPEN_MS;
  const open = () => {
    source = new EventSource(url);
    attach(source);
    source.addEventListener("open", () => {
      wait = REOPEN_MS;
    });
    source.addEventListener("error", () => {
      // Closing it ourselves (maybe in a listener just before this one) is not giving up.
      if (isDone || source.readyState !== EventSource.CLOSED || timer !== undefined) return;
      timer = window.setTimeout(() => {
        timer = undefined;
        open();
      }, wait);
      wait = Math.min(wait * 2, REOPEN_MAX_MS);
    });
  };
  open();
  return () => {
    isDone = true;
    window.clearTimeout(timer);
    source.close();
  };
}
