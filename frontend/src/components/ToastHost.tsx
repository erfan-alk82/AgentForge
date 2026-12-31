import { useEffect, useRef, useState } from "react";
import { CheckCircle2, X } from "lucide-react";
import { onToast, type Toast } from "../lib/toast";

const VISIBLE_MS = 4000;
const MAX_VISIBLE = 3;

/** Shows `toast()` messages. Mount once; the live region exists before any message does. */
export function ToastHost() {
  const [items, setItems] = useState<Toast[]>([]);
  const timers = useRef(new Map<number, number>());

  useEffect(() => {
    const pending = timers.current;
    const stop = onToast((item) => {
      setItems((current) => [...current, item].slice(-MAX_VISIBLE));
      pending.set(
        item.id,
        window.setTimeout(() => {
          pending.delete(item.id);
          setItems((current) => current.filter((t) => t.id !== item.id));
        }, VISIBLE_MS),
      );
    });
    return () => {
      stop();
      for (const timer of pending.values()) window.clearTimeout(timer);
      pending.clear();
    };
  }, []);

  const dismiss = (id: number) => {
    window.clearTimeout(timers.current.get(id));
    timers.current.delete(id);
    setItems((current) => current.filter((t) => t.id !== id));
  };

  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((item) => (
        <div key={item.id} className="toast">
          <CheckCircle2 size={18} aria-hidden />
          <span dir="auto" className="toast__message">{item.message}</span>
          <button
            type="button"
            className="icon-btn toast__close"
            aria-label="Dismiss"
            onClick={() => dismiss(item.id)}
          >
            <X size={16} aria-hidden />
          </button>
        </div>
      ))}
    </div>
  );
}
