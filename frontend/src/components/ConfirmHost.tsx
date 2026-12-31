import { useEffect, useId, useRef, useState } from "react";
import { AlertTriangle, HelpCircle } from "lucide-react";
import { registerConfirmHandler, type ConfirmRequest } from "../lib/confirm";

type Pending = { request: ConfirmRequest; resolve: (confirmed: boolean) => void };

/**
 * Renders the dialog behind `confirmAction()`. Mount once, near the root.
 *
 * A native modal <dialog>: the browser traps focus, closes it on Escape and gives
 * focus back to the control that opened it. Cancel is focused first, so a stray
 * Enter never deletes anything.
 */
export function ConfirmHost() {
  const id = useId();
  const [pending, setPending] = useState<Pending | null>(null);
  const openRef = useRef<Pending | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const unregister = registerConfirmHandler(
      (request) =>
        new Promise<boolean>((resolve) => {
          // One question at a time; a second one while the first is open is declined.
          if (openRef.current) {
            resolve(false);
            return;
          }
          openRef.current = { request, resolve };
          setPending(openRef.current);
        }),
    );
    return () => {
      unregister();
      openRef.current?.resolve(false);
      openRef.current = null;
    };
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!pending || !dialog) return;
    if (!dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    }
    cancelRef.current?.focus();
  }, [pending]);

  if (!pending) return null;

  const answer = (confirmed: boolean) => {
    // Close before unmounting, so the browser can restore focus.
    const dialog = dialogRef.current;
    if (dialog && typeof dialog.close === "function") dialog.close();
    openRef.current = null;
    setPending(null);
    pending.resolve(confirmed);
  };
  const isDanger = pending.request.tone === "danger";
  const Icon = isDanger ? AlertTriangle : HelpCircle;

  return (
    <dialog
      ref={dialogRef}
      className="confirm"
      role="alertdialog"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-message`}
      data-tone={pending.request.tone ?? "default"}
      onCancel={(event) => {
        event.preventDefault();
        answer(false);
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) answer(false);
      }}
    >
      <div className="confirm__body">
        <span className="confirm__icon" aria-hidden>
          <Icon size={20} />
        </span>
        <div>
          <h2 dir="auto" className="confirm__title" id={`${id}-title`}>
            {pending.request.confirmLabel}
          </h2>
          <p dir="auto" className="confirm__message" id={`${id}-message`}>
            {pending.request.message}
          </p>
          {pending.request.details}
        </div>
      </div>
      <div className="confirm__actions">
        <button ref={cancelRef} type="button" className="btn" onClick={() => answer(false)}>
          Cancel
        </button>
        <button
          type="button"
          className={`btn ${isDanger ? "btn--destructive" : "btn--primary"}`}
          onClick={() => answer(true)}
        >
          {pending.request.confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
