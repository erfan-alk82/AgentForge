/** Asking the user to confirm an action, in the app's own dialog. */

import type { ReactNode } from "react";

export type ConfirmRequest = {
  /** What will happen, as a question or a short sentence. */
  message: string;
  /** More to read before deciding, shown under the message. */
  details?: ReactNode;
  /** The verb on the confirming button, e.g. "Delete agent". */
  confirmLabel: string;
  /** "danger" for actions that remove something. */
  tone?: "default" | "danger";
};

type Handler = (request: ConfirmRequest) => Promise<boolean>;

let handler: Handler | null = null;

/** Called by ConfirmHost while it is mounted. Returns a function that unregisters it. */
export function registerConfirmHandler(next: Handler): () => void {
  handler = next;
  return () => {
    if (handler === next) handler = null;
  };
}

/**
 * Resolves to true when the user confirms. Without a mounted ConfirmHost (isolated
 * component tests) it falls back to the browser's own dialog.
 */
export function confirmAction(request: ConfirmRequest): Promise<boolean> {
  if (handler) return handler(request);
  return Promise.resolve(window.confirm(request.message));
}
