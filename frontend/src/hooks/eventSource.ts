/** How long to wait before opening a stream again after the browser gave up on it. */
export const REOPEN_MS = 3_000;

/**
 * An EventSource reconnects on its own after a dropped connection, but gives up for good
 * when the server answers with an error (a restart behind a proxy does that). This one
 * then starts over. `attach` adds the listeners to each new source; returns a close.
 */
export function openEventSource(url: string, attach: (source: EventSource) => void): () => void {
  let source: EventSource;
  let timer: number | undefined;
  let isDone = false;
  const open = () => {
    source = new EventSource(url);
    attach(source);
    source.addEventListener("error", () => {
      // Closing it ourselves (maybe in a listener just before this one) is not giving up.
      if (isDone || source.readyState !== EventSource.CLOSED || timer !== undefined) return;
      timer = window.setTimeout(() => {
        timer = undefined;
        open();
      }, REOPEN_MS);
    });
  };
  open();
  return () => {
    isDone = true;
    window.clearTimeout(timer);
    source.close();
  };
}
