import { confirmAction } from "../lib/confirm";

/**
 * Closing a form with unsaved input asks first, and it cannot be closed while it is saving.
 * Use the returned function for Cancel, the close button and Escape.
 */
export function useDiscardGuard(isDirty: boolean, onClose: () => void, isBusy = false) {
  return async () => {
    if (isBusy) return;
    if (isDirty) {
      const discard = await confirmAction({
        message: "Discard your changes?",
        confirmLabel: "Discard changes",
        tone: "danger",
      });
      if (!discard) return;
    }
    onClose();
  };
}
