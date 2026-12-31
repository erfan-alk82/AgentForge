import { RotateCw, WifiOff, XCircle } from "lucide-react";

/** A failed load: what went wrong, and a way to try again. */
export function LoadError({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void | Promise<void>;
}) {
  return (
    <div className="notice notice--error load-error" role="alert">
      <XCircle size={16} aria-hidden />
      <span dir="auto" className="load-error__message">{message}</span>
      <button type="button" className="btn load-error__retry" onClick={() => void onRetry()}>
        <RotateCw size={14} aria-hidden /> Try again
      </button>
    </div>
  );
}

/** A refresh failed: what is shown stays, and says that it may be out of date. */
export function StaleNotice({ onRetry }: { onRetry: () => void | Promise<void> }) {
  return (
    <div className="notice load-error" role="status">
      <WifiOff size={16} aria-hidden />
      <span className="load-error__message">
        Couldn’t refresh. What you see was loaded earlier.
      </span>
      <button type="button" className="btn load-error__retry" onClick={() => void onRetry()}>
        <RotateCw size={14} aria-hidden /> Try again
      </button>
    </div>
  );
}

/** Content that is on its way: the label says what, the rows hold its place. */
export function LoadingState({ label, rows = 3 }: { label: string; rows?: number }) {
  return (
    <div className="loading-state" role="status">
      <p dir="auto" className="working">{label}</p>
      <div className="loading-state__rows" aria-hidden>
        {Array.from({ length: rows }, (_, index) => (
          <span key={index} className="skeleton loading-state__row" />
        ))}
      </div>
    </div>
  );
}

/** Shown across the top of the app while the backend can't be reached. */
export function ConnectionBanner({ onRetry }: { onRetry: () => void | Promise<void> }) {
  return (
    <div className="connection" role="alert">
      <WifiOff size={16} aria-hidden />
      <span className="connection__message">
        Can’t reach the AgentForge backend. Check that it’s running; this page reconnects by itself.
      </span>
      <button type="button" className="btn connection__retry" onClick={() => void onRetry()}>
        Try now
      </button>
    </div>
  );
}
