import { useEffect, useRef, useState } from "react";
import { AlertCircle, Check, Copy } from "lucide-react";

const FEEDBACK_MS = 1800;

type State = "idle" | "copied" | "failed";

type Props = {
  text: string;
  /** What is being copied, for the accessible name: "Copy output". */
  what: string;
  /** Show the word next to the icon. Off: icon only, with a tooltip. */
  showLabel?: boolean;
  className?: string;
};

/** Copies `text` and says so for a moment. A blocked clipboard is reported, not swallowed. */
export function CopyButton({ text, what, showLabel = false, className = "" }: Props) {
  const [state, setState] = useState<State>("idle");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = async () => {
    window.clearTimeout(timer.current);
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
    timer.current = window.setTimeout(() => setState("idle"), FEEDBACK_MS);
  };

  const Icon = state === "copied" ? Check : state === "failed" ? AlertCircle : Copy;
  const word = state === "copied" ? "Copied" : state === "failed" ? "Couldn’t copy" : "Copy";
  const name = state === "idle" ? `Copy ${what}` : word;
  return (
    <button
      type="button"
      className={`copy-btn ${className}`.trim()}
      data-state={state}
      data-icon-only={!showLabel}
      aria-label={name}
      title={name}
      onClick={() => void copy()}
    >
      <Icon size={14} aria-hidden />
      {showLabel && <span>{word}</span>}
      <span className="visually-hidden" role="status">
        {state === "idle" ? "" : word}
      </span>
    </button>
  );
}
