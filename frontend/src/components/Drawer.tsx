import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

type Props = {
  isOpen: boolean;
  title: ReactNode;
  /** One line under the title: what this panel is for. */
  description?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  /** Sticky footer, usually Cancel + the primary action. */
  footer?: ReactNode;
  size?: "md" | "lg";
  /** Wrap the body and footer in a form so Enter submits. */
  onSubmit?: () => void;
};

/**
 * A side panel built on the native modal <dialog>: focus moves in and is
 * trapped, Escape closes it, and focus returns to the opener on close.
 */
export function Drawer({
  isOpen,
  title,
  description,
  onClose,
  children,
  footer,
  size = "md",
  onSubmit,
}: Props) {
  const id = useId();
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (isOpen && !dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    } else if (!isOpen && dialog.open) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [isOpen]);

  // Many panels are simply removed when they close. Closing the dialog first lets the browser
  // give focus back to the opener; a removed open dialog drops it to the top of the page.
  useLayoutEffect(() => {
    const dialog = ref.current;
    return () => {
      if (dialog?.open && typeof dialog.close === "function") dialog.close();
    };
  }, []);

  const content = (
    <>
      <header className="drawer__head">
        <div className="drawer__titles">
          <h2 dir="auto" className="drawer__title" id={`${id}-title`}>
            {title}
          </h2>
          {description && (
            <p dir="auto" className="drawer__description" id={`${id}-desc`}>
              {description}
            </p>
          )}
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close panel">
          <X size={18} aria-hidden />
        </button>
      </header>
      <div className="drawer__body">{children}</div>
      {footer && <footer className="drawer__foot">{footer}</footer>}
    </>
  );

  return createPortal(
    <dialog
      ref={ref}
      className="drawer"
      data-size={size}
      aria-labelledby={`${id}-title`}
      aria-describedby={description ? `${id}-desc` : undefined}
      onCancel={(event) => {
        // React owns the open state: Escape asks the parent to close.
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        // A click on the backdrop lands on the dialog element itself. It never closes a form:
        // one stray click must not lose what was typed.
        if (!onSubmit && event.target === event.currentTarget) onClose();
      }}
    >
      {isOpen &&
        (onSubmit ? (
          <form
            className="drawer__form"
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              event.stopPropagation();
              onSubmit();
            }}
          >
            {content}
          </form>
        ) : (
          <div dir="auto" className="drawer__form">{content}</div>
        ))}
    </dialog>,
    document.body,
  );
}
